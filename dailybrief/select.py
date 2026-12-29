"""Choose the news: filter, merge duplicates, rank, fill the front page and the sections.

Every candidate ends up either in the edition or in the left-out list with a reason.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from .feeds import Item
from .text import KeywordMatcher, normalize_url, similar_titles, title_tokens

NEVER = datetime.min.replace(tzinfo=UTC)  # sorts items without a time last


@dataclass
class Story:
    """A cluster of items about the same story. The lead item comes from the highest-priority source."""

    items: list[Item]
    boost: str | None = None
    reason: str = ""
    tokens: frozenset[str] = field(default_factory=frozenset)

    @property
    def lead(self) -> Item:
        return self.items[0]

    @property
    def outlets(self) -> list[str]:
        """Distinct outlet names covering the story (two tagesschau feeds count once)."""
        return list(dict.fromkeys(i.source for i in self.items))

    @property
    def coverage(self) -> int:
        return len(self.outlets)

    @property
    def newest(self) -> datetime:
        times = [i.published for i in self.items if i.published]
        return max(times) if times else NEVER


def left_out(item: Item, reason: str) -> dict:
    return {
        "title": item.title,
        "link": item.link,
        "source": item.source,
        "source_id": item.source_id,
        "section": item.section,
        "language": item.language,
        "paywall": item.paywall,
        "published": item.published.isoformat() if item.published else None,
        "reason": reason,
    }


def window_label(hours: int) -> str:
    return f"{hours // 24}-day window" if hours % 24 == 0 and hours > 24 else f"{hours}-hour window"


def screen(items: list[Item], config: dict, seen: dict[str, str], now: datetime) -> tuple[list[Item], list[dict]]:
    """Drop items outside the time window, already published, or muted."""
    windows = {s["id"]: s["window_hours"] for s in config["sections"]}
    muted = KeywordMatcher(config["keywords"]["muted"])
    keep, dropped = [], []
    for item in items:
        hours = windows[item.section]
        if item.published and now - item.published > timedelta(hours=hours):
            dropped.append(left_out(item, f"older than the {window_label(hours)}"))
        elif normalize_url(item.link) in seen:
            dropped.append(left_out(item, f"already in the edition of {seen[normalize_url(item.link)]}"))
        elif keyword := muted.first_match(item.title, item.summary):
            dropped.append(left_out(item, f"muted: {keyword}"))
        else:
            keep.append(item)
    return keep, dropped


def cluster(items: list[Item], config: dict) -> tuple[list[Story], list[dict]]:
    """Merge items with the same normalized URL or a similar headline.

    Items are visited in source priority order (the order in config.yaml), so the lead
    headline of a story comes from the first-listed source that covered it.
    """
    priority = {s["id"]: i for i, s in enumerate(config["sources"])}
    dedupe = config["edition"]["dedupe"]
    ordered = sorted(items, key=lambda i: (priority.get(i.source_id, 999), -(i.published or NEVER).timestamp()))
    stories: list[Story] = []
    by_url: dict[str, Story] = {}
    duplicates = []
    for item in ordered:
        url = normalize_url(item.link)
        tokens = title_tokens(item.title)
        match = by_url.get(url) or next(
            (
                s
                for s in stories
                if similar_titles(tokens, s.tokens, dedupe["title_overlap"], dedupe["min_shared_words"])
            ),
            None,
        )
        if match:
            match.items.append(item)
            duplicates.append(
                left_out(item, f"duplicate of “{match.lead.title}” ({match.lead.source}), linked as extra coverage")
            )
        else:
            match = Story(items=[item], tokens=tokens)
            stories.append(match)
        by_url[url] = match
    return stories, duplicates


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def recency_key(story: Story) -> tuple:
    return (story.coverage, story.newest)


def pick_front_page(stories: list[Story], config: dict) -> list[Story]:
    """The biggest stories across front-page sections: most outlets first, then newest. Boosts are ignored."""
    eligible_sections = {s["id"] for s in config["sections"] if s["front_page"]}
    rules = config["edition"]["front_page"]
    chosen: list[Story] = []
    per_source: dict[str, int] = {}
    for story in sorted((s for s in stories if s.lead.section in eligible_sections), key=recency_key, reverse=True):
        if len(chosen) == rules["size"]:
            break
        if per_source.get(story.lead.source, 0) >= rules["max_per_source"]:
            continue
        per_source[story.lead.source] = per_source.get(story.lead.source, 0) + 1
        story.reason = (
            f"front page: reported by {story.coverage} sources"
            if story.coverage > 1
            else "front page: among the newest stories across sections"
        )
        chosen.append(story)
    return chosen


def fill_section(section: dict, stories: list[Story], config: dict) -> tuple[list[Story], list[dict]]:
    boost_weight = config["keywords"]["boost_weight"]
    max_per_source = config["edition"]["max_per_source_in_section"]
    by_time = sorted(stories, key=lambda s: s.newest, reverse=True)
    ranked = sorted(stories, key=lambda s: (s.coverage + (boost_weight if s.boost else 0), s.newest), reverse=True)
    chosen, dropped, per_source = [], [], {}
    limited: set[int] = set()  # stories skipped because their outlet had its share
    for story in ranked:
        source = story.lead.source
        if len(chosen) >= section["limit"]:
            dropped.append(left_out(story.lead, "section full"))
            continue
        if per_source.get(source, 0) >= max_per_source:
            dropped.append(left_out(story.lead, f"source limit: {max_per_source} per section"))
            limited.add(id(story))
            continue
        per_source[source] = per_source.get(source, 0) + 1
        parts = []
        if story.coverage > 1:
            parts.append(f"reported by {story.coverage} sources")
        elif story.lead.published is None:
            parts.append("time not provided, ranked last")
        else:
            newer = by_time[: by_time.index(story)]
            if not newer:
                parts.append("newest in section")
            elif any(id(s) in limited for s in newer):
                parts.append(f"newest from {source}; newer stories hit the source limit")
            else:
                parts.append(f"{ordinal(len(newer) + 1)} newest in section")
        if story.boost:
            parts.append(f"boosted: {story.boost}")
        story.reason = " · ".join(parts)
        chosen.append(story)
    return chosen, dropped


def select_news(items: list[Item], config: dict, seen: dict[str, str], now: datetime) -> dict:
    """Run the whole news selection. Returns front page, sections and the left-out list."""
    fresh, dropped = screen(items, config, seen, now)
    stories, duplicates = cluster(fresh, config)
    dropped += duplicates

    boosted = KeywordMatcher(config["keywords"]["boosted"])
    for story in stories:
        story.boost = next((kw for i in story.items if (kw := boosted.first_match(i.title, i.summary))), None)

    front = pick_front_page(stories, config)
    front_ids = {id(s) for s in front}
    sections = []
    for section in config["sections"]:
        pool = [s for s in stories if s.lead.section == section["id"] and id(s) not in front_ids]
        chosen, rest = fill_section(section, pool, config)
        dropped += rest
        sections.append((section, chosen))
    return {"front": front, "sections": sections, "left_out": dropped}
