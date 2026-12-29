"""Fetch and parse news sources (RSS/Atom feeds and the Hacker News search API)."""

from __future__ import annotations

import calendar
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import feedparser

from .http import FetchError, HttpClient
from .text import clean_text, safe_url, truncate


@dataclass
class Item:
    """One headline from one source. `summary` is only used for keyword matching and never stored."""

    title: str
    link: str
    source_id: str
    source: str
    section: str
    language: str
    paywall: str
    published: datetime | None
    teaser: str | None = None
    summary: str = ""
    discussion: str | None = None


def _entry_time(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        parsed = entry.get(key)
        if parsed:
            return datetime.fromtimestamp(calendar.timegm(parsed), tz=UTC)
    return None


def _item(source: dict, title: str, link: str, published, summary: str, teaser_max: int) -> Item:
    teaser = truncate(summary, teaser_max) if source["teaser_allowed"] and summary and teaser_max else None
    return Item(
        title=title,
        link=link,
        source_id=source["id"],
        source=source["name"],
        section=source["section"],
        language=source["language"],
        paywall=source["paywall"],
        published=published,
        teaser=teaser,
        summary=summary,
    )


def parse_feed(data: bytes, source: dict, teaser_max: int) -> list[Item]:
    """Parse RSS 0.9x/1.0/2.0 or Atom. Entries without a title or an http(s) link are skipped."""
    feed = feedparser.parse(data)
    if feed.bozo and not feed.entries:
        raise FetchError(f"not a valid feed ({type(feed.bozo_exception).__name__})")
    items = []
    for entry in feed.entries[: source["max_items"]]:
        title = clean_text(entry.get("title"))
        link = safe_url(entry.get("link"))
        if not title or not link:
            continue
        summary = clean_text(entry.get("summary") or entry.get("description"))
        items.append(_item(source, title, link, _entry_time(entry), summary, teaser_max))
    return items


def hn_url(source: dict, now: datetime, hours: int) -> str:
    since = int((now - timedelta(hours=hours)).timestamp())
    query = {
        "tags": "story",
        "numericFilters": f"points>={source.get('min_points', 0)},created_at_i>{since}",
        "hitsPerPage": source["max_items"],
    }
    return f"{source['url']}?{urlencode(query)}"


def parse_hn(data: bytes, source: dict) -> list[Item]:
    """Hacker News stories via Algolia. The headline links to the article; the discussion is kept separately."""
    hits = json.loads(data).get("hits", [])
    items = []
    for hit in hits[: source["max_items"]]:
        title = clean_text(hit.get("title"))
        discussion = f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
        link = safe_url(hit.get("url")) or discussion
        if not title:
            continue
        created = hit.get("created_at_i")
        published = datetime.fromtimestamp(created, tz=UTC) if isinstance(created, int) else None
        item = _item(source, title, link, published, "", 0)
        item.discussion = discussion
        items.append(item)
    return items


def fetch_source(client: HttpClient, source: dict, now: datetime, window_hours: int, teaser_max: int) -> list[Item]:
    if source["type"] == "hn_api":
        return parse_hn(client.get(hn_url(source, now, window_hours)), source)
    return parse_feed(client.get(source["url"]), source, teaser_max)
