from datetime import UTC, datetime

import pytest

from dailybrief.feeds import parse_feed, parse_hn
from dailybrief.http import FetchError
from dailybrief.text import clean_text, normalize_url, safe_url, truncate

from .conftest import fixture

SOURCE = {
    "id": "example",
    "name": "Example",
    "section": "politics",
    "language": "en",
    "paywall": "free",
    "max_items": 30,
    "teaser_allowed": True,
}


def test_rss_items_have_title_link_and_time():
    items = parse_feed(fixture("rss2.xml"), SOURCE, 200)
    assert [i.title for i in items] == [
        "Parliament approves new climate budget after long debate",
        "Storm warning for the North Sea coast",
        "Item without a date",
    ]
    assert items[0].published == datetime(2026, 12, 29, 5, 30, tzinfo=UTC)
    assert items[0].source == "Example" and items[0].language == "en"


def test_missing_time_stays_missing():
    items = parse_feed(fixture("rss2.xml"), SOURCE, 200)
    assert items[2].published is None  # never replaced by the fetch time


def test_non_http_links_and_empty_titles_are_dropped():
    links = [i.link for i in parse_feed(fixture("rss2.xml"), SOURCE, 200)]
    assert not any(link.startswith("javascript:") for link in links)
    assert "https://news.example.org/no-title" not in links


def test_teaser_is_plain_text_and_at_most_200_chars():
    teaser = parse_feed(fixture("rss2.xml"), SOURCE, 200)[0].teaser
    assert "<" not in teaser and "&amp;" not in teaser and "historic & overdue" in teaser
    assert len(teaser) <= 200 and teaser.endswith("…")


def test_no_teaser_when_not_allowed():
    items = parse_feed(fixture("rss2.xml"), {**SOURCE, "teaser_allowed": False}, 200)
    assert all(i.teaser is None for i in items)
    assert items[0].summary  # still available for keyword matching, never stored


def test_atom_uses_published_then_updated_and_strips_markup():
    items = parse_feed(fixture("atom.xml"), SOURCE, 200)
    assert items[0].title == "Neue Chips: Hersteller kündigt schnellere Prozessoren an"
    assert items[0].published == datetime(2026, 12, 29, 5, 45, tzinfo=UTC)
    assert items[1].published == datetime(2026, 12, 28, 22, 15, tzinfo=UTC)


def test_max_items_is_respected():
    assert len(parse_feed(fixture("rss2.xml"), {**SOURCE, "max_items": 1}, 200)) == 1


def test_garbage_is_a_fetch_error():
    with pytest.raises(FetchError):
        parse_feed(b"<html><body>Not a feed", SOURCE, 200)


def test_hacker_news_links_article_and_keeps_discussion():
    items = parse_hn(fixture("hn.json"), {**SOURCE, "max_items": 30})
    assert items[0].link == "https://example.dev/paper"
    assert items[0].discussion == "https://news.ycombinator.com/item?id=4100001"
    assert items[1].link == items[1].discussion  # Ask HN has no external URL


def test_helpers():
    assert clean_text("<p>A &amp; B</p>\n  C") == "A & B C"
    assert truncate("one two three", 9) == "one two…"
    assert safe_url("ftp://x.example/a") is None and safe_url("https://x.example/a")
    assert normalize_url("http://www.Example.org/a/?utm_source=x&id=2#top") == "https://example.org/a?id=2"
