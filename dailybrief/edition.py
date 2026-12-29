"""Build one edition and keep the archive files (index, candidates, source status) in order.

Data directory layout (the `data` branch):
    editions/YYYY-MM-DD.json    one frozen edition per day
    candidates/YYYY-MM-DD.json  everything considered, with reasons; kept for 14 days
    index.json                  list of editions, rebuilt from editions/ on every run
    search/YYYY-MM.json         search data per month, rebuilt with the index
    status.json                 last attempt and last success per source
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import papers as P
from .feeds import Item, fetch_source
from .http import FetchError, HttpClient
from .select import Story, select_news
from .status import SourceReport
from .text import normalize_url

SCHEMA_VERSION = 1
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class AllSourcesFailed(RuntimeError):
    """Every source failed: no edition is written and the run must fail."""


# ---------- Files ----------


def write_json(path: Path, data) -> None:
    """Write atomically so a crash never leaves a half-written file in the archive."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def edition_dates(data_dir: Path) -> list[str]:
    return sorted(p.stem for p in (data_dir / "editions").glob("????-??-??.json"))


def rebuild_index(data_dir: Path, now: datetime) -> dict:
    """The index lists exactly the editions that exist. Missing days stay missing."""
    entries = []
    for date in edition_dates(data_dir):
        ed = read_json(data_dir / "editions" / f"{date}.json")
        entries.append(
            {
                "date": date,
                "edition_number": ed["edition_number"],
                "stories": len(ed["front_page"]) + sum(len(s["stories"]) for s in ed["sections"]),
                "papers": sum(len(g["papers"]) for g in ed["papers"]),
            }
        )
    index = {
        "schema_version": SCHEMA_VERSION,
        "updated": now.isoformat(timespec="seconds"),
        "editions": entries,
        "search_months": rebuild_search(data_dir),
    }
    write_json(data_dir / "index.json", index)
    return index


def search_entries(ed: dict) -> list[dict]:
    """Everything an edition showed, flattened, with the metadata every item must display."""
    stories = [("front", s) for s in ed["front_page"]] + [
        (sec["id"], s) for sec in ed["sections"] for s in sec["stories"]
    ]
    entries = [
        {
            "kind": "story",
            "date": ed["date"],
            "id": s["id"],
            "title": s["title"],
            "link": s["link"],
            "source": s["source"],
            "source_id": s["source_id"],
            "section": s["section"],
            "front_page": place == "front",
            "language": s["language"],
            "paywall": s["paywall"],
            "published": s["published"],
            "reason": s["reason"],
            "also": [{"source": a["source"], "link": a["link"]} for a in s["also"]],
        }
        for place, s in stories
    ]
    entries += [
        {
            "kind": "paper",
            "date": ed["date"],
            "group": group["title"],
            **{
                k: p[k]
                for k in (
                    "arxiv_id",
                    "title",
                    "link",
                    "authors",
                    "submitted",
                    "category",
                    "venue",
                    "preprint",
                    "score",
                    "score_source",
                    "retrieved",
                    "reason",
                )
            },
        }
        for group in ed["papers"]
        for p in group["papers"]
    ]
    return entries


def rebuild_search(data_dir: Path) -> list[str]:
    """One search file per month (search/YYYY-MM.json), so the browser loads only what a search needs."""
    months: dict[str, list[dict]] = {}
    for date in edition_dates(data_dir):
        months.setdefault(date[:7], []).extend(search_entries(read_json(data_dir / "editions" / f"{date}.json")))
    for month, entries in months.items():
        write_json(data_dir / "search" / f"{month}.json", {"month": month, "items": entries})
    return sorted(months)


def seen_before(data_dir: Path, today: str, lookback_days: int) -> dict[str, str]:
    """Normalized links and paper keys from recent editions, mapped to the edition date."""
    cutoff = (datetime.fromisoformat(today) - timedelta(days=lookback_days)).date().isoformat()
    seen: dict[str, str] = {}
    for date in edition_dates(data_dir):
        if not cutoff <= date < today:
            continue
        ed = read_json(data_dir / "editions" / f"{date}.json")
        stories = ed["front_page"] + [s for sec in ed["sections"] for s in sec["stories"]]
        for story in stories:
            for link in [story["link"], *(a["link"] for a in story.get("also", []))]:
                seen[normalize_url(link)] = date
        for group in ed["papers"]:
            for paper in group["papers"]:
                seen[f"paper:{paper['arxiv_id'] or paper['link']}"] = date
    return seen


def prune_candidates(data_dir: Path, today: str, keep_days: int) -> None:
    cutoff = (datetime.fromisoformat(today) - timedelta(days=keep_days)).date().isoformat()
    for path in (data_dir / "candidates").glob("????-??-??.json"):
        if path.stem < cutoff:
            path.unlink()


def update_status(data_dir: Path, report: SourceReport, now: datetime) -> None:
    status = read_json(data_dir / "status.json", {"sources": {}})
    stamp = now.isoformat(timespec="seconds")
    for entry in report.ok.values():
        status["sources"][entry["id"]] = {
            "name": entry["name"],
            "last_attempt": stamp,
            "last_success": stamp,
            "last_error": None,
            "items": entry["items"],
        }
    for entry in report.failed.values():
        previous = status["sources"].get(entry["id"], {})
        status["sources"][entry["id"]] = {
            "name": entry["name"],
            "last_attempt": stamp,
            "last_success": previous.get("last_success"),
            "last_error": entry["error"],
            "items": 0,
        }
    status["updated"] = stamp
    write_json(data_dir / "status.json", status)


# ---------- Output shapes ----------


def iso(dt: datetime | None, tz: ZoneInfo) -> str | None:
    return dt.astimezone(tz).isoformat() if dt else None


def item_id(item: Item) -> str:
    return hashlib.sha1(normalize_url(item.link).encode()).hexdigest()[:12]


def story_dict(story: Story, tz: ZoneInfo) -> dict:
    lead = story.lead
    # One extra link per other outlet: every outlet that covered the story stays reachable.
    first_per_outlet = {}
    for item in story.items[1:]:
        if item.source != lead.source:
            first_per_outlet.setdefault(item.source, item)
    others = list(first_per_outlet.values())
    return {
        "id": item_id(lead),
        "title": lead.title,
        "link": lead.link,
        "source": lead.source,
        "source_id": lead.source_id,
        "section": lead.section,
        "language": lead.language,
        "paywall": lead.paywall,
        "published": iso(lead.published, tz),
        "teaser": lead.teaser,
        "discussion": lead.discussion,
        "reason": story.reason,
        "also": [
            {
                "source": i.source,
                "source_id": i.source_id,
                "title": i.title,
                "link": i.link,
                "published": iso(i.published, tz),
            }
            for i in others
        ],
    }


def skim_minutes(stories: list[dict], paper_count: int, reading: dict) -> int:
    seconds = (
        len(stories) * reading["seconds_per_story"]
        + sum(1 for s in stories if s["teaser"]) * reading["seconds_per_teaser"]
        + paper_count * reading["seconds_per_paper"]
    )
    return max(1, math.ceil(seconds / 60))


# ---------- Gathering ----------


def gather_news(client: HttpClient, config: dict, now: datetime, report: SourceReport) -> list[Item]:
    windows = {s["id"]: s["window_hours"] for s in config["sections"]}
    items: list[Item] = []
    for source in config["sources"]:
        if not source["enabled"]:
            continue
        try:
            got = fetch_source(client, source, now, windows[source["section"]], config["edition"]["teaser_max_chars"])
        except (FetchError, ValueError) as exc:
            report.failure(source["id"], source["name"], str(exc))
            continue
        report.success(source["id"], source["name"], len(got))
        items.extend(got)
    return items


def gather_papers(client: HttpClient, config: dict, now: datetime, seen: dict, report: SourceReport) -> list[dict]:
    """Groups in priority order; a paper found by several groups is shown once, in the first."""
    settings = config["papers"]
    used = {key.removeprefix("paper:") for key in seen if key.startswith("paper:")}
    groups = []

    my = settings["my_field"]
    if my["enabled"]:
        try:
            found = P.fetch_my_field(client, my, now)
            report.success("arxiv", "arXiv API", len(found))
            groups.append(("my_field", my, P.pick(found, my["limit"], used, None), None))
        except FetchError as exc:
            report.failure("arxiv", "arXiv API", str(exc))
            groups.append(("my_field", my, [], f"Skipped: arXiv API unavailable ({exc})."))

    trending = settings["trending"]
    if trending["enabled"]:
        found = P.fetch_trending(client, trending, now, report)
        picked = P.pick(found, trending["limit"], used, trending["max_per_category"])
        groups.append(("trending", trending, picked, None if found else "Skipped: no trending data available."))

    rising = settings["rising"]
    if rising["enabled"]:
        days = ", ".join(d.capitalize() for d in rising["weekdays"])
        if WEEKDAYS[now.weekday()] in rising["weekdays"]:
            try:
                found = P.fetch_rising(client, rising, now, report)
                report.success("semantic-scholar", "Semantic Scholar", len(found))
                groups.append(
                    ("rising", rising, P.pick(found, rising["limit"], used, rising["max_per_category"]), None)
                )
            except (FetchError, ValueError) as exc:
                report.failure("semantic-scholar", "Semantic Scholar", str(exc))
                groups.append(("rising", rising, [], f"Skipped: Semantic Scholar unavailable ({exc})."))
        else:
            groups.append(("rising", rising, [], f"Appears on {days} only."))

    tz = ZoneInfo(config["edition"]["timezone"])
    return [
        {"id": gid, "title": s["title"], "note": note, "papers": [p.to_dict(now, tz) for p in chosen]}
        for gid, s, chosen, note in groups
    ]


# ---------- Building ----------


def build(
    config: dict,
    data_dir: Path,
    client: HttpClient,
    now: datetime,
    *,
    force: bool = False,
    commit: str = "uncommitted",
    config_url: str | None = None,
) -> str:
    """Build today's edition. Returns 'created', 'rebuilt' or 'exists'. Raises AllSourcesFailed."""
    tz = ZoneInfo(config["edition"]["timezone"])
    local_now = now.astimezone(tz)
    today = local_now.date().isoformat()
    path = data_dir / "editions" / f"{today}.json"
    previous = read_json(path)
    if previous and not force:
        return "exists"  # editions are frozen once published

    report = SourceReport()
    seen = seen_before(data_dir, today, config["edition"]["repeat_lookback_days"])
    items = gather_news(client, config, now, report)
    paper_groups = gather_papers(client, config, now, seen, report)
    if report.everything_failed:
        raise AllSourcesFailed("; ".join(f"{f['name']}: {f['error']}" for f in report.failed.values()))

    news = select_news(items, config, seen, now)
    front = [story_dict(s, tz) for s in news["front"]]
    sections = [
        {"id": sec["id"], "title": sec["title"], "stories": [story_dict(s, tz) for s in chosen]}
        for sec, chosen in news["sections"]
    ]
    all_stories = front + [s for sec in sections for s in sec["stories"]]
    paper_count = sum(len(g["papers"]) for g in paper_groups)

    number = previous["edition_number"] if previous else len(edition_dates(data_dir)) + 1
    notes = list(previous.get("notes", [])) if previous else []
    if previous:
        notes.append({"date": local_now.isoformat(timespec="seconds"), "text": change_note(previous, all_stories)})

    edition = {
        "schema_version": SCHEMA_VERSION,
        "date": today,
        "edition_number": number,
        "created_at": local_now.isoformat(timespec="seconds"),
        "timezone": config["edition"]["timezone"],
        "config_commit": commit,
        "config_url": config_url,
        "skim_minutes": skim_minutes(all_stories, paper_count, config["edition"]["reading"]),
        "stats": {
            "sources_checked": report.checked,
            "sources_failed": list(report.failed.values()),
            "items_found": len(items),
            "items_selected": len(all_stories) + paper_count,
        },
        "front_page": front,
        "sections": sections,
        "papers": paper_groups,
        "notes": notes,
    }
    if previous:
        edition["first_created_at"] = previous.get("first_created_at", previous["created_at"])

    write_json(path, edition)
    write_json(
        data_dir / "candidates" / f"{today}.json",
        {
            "date": today,
            "created_at": local_now.isoformat(timespec="seconds"),
            "left_out": sorted(news["left_out"], key=lambda c: (c["section"], c["source"], c["title"])),
        },
    )
    prune_candidates(data_dir, today, config["edition"]["candidate_retention_days"])
    update_status(data_dir, report, local_now)
    rebuild_index(data_dir, local_now)
    return "rebuilt" if previous else "created"


def change_note(previous: dict, stories: list[dict]) -> str:
    before = {s["link"] for s in previous["front_page"]} | {
        s["link"] for sec in previous["sections"] for s in sec["stories"]
    }
    after = {s["link"] for s in stories}
    return (
        "Rebuilt by a manual run with the force option: "
        f"{len(after - before)} stories added, {len(before - after)} removed."
    )
