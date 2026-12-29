"""Shared test helpers: a fixed clock, the real config, a fake HTTP client and an item factory."""

from __future__ import annotations

import copy
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dailybrief.config import load_config
from dailybrief.feeds import Item
from dailybrief.http import FetchError

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 29, 6, 0, tzinfo=UTC)  # 07:00 in Berlin
_CONFIG = load_config()


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


@pytest.fixture
def config() -> dict:
    return copy.deepcopy(_CONFIG)


@pytest.fixture
def small_config(config) -> dict:
    """Two RSS sources and no papers: enough to exercise a whole build offline."""
    base = {k: v for k, v in config["sources"][0].items() if k not in ("id", "name", "url", "section")}
    config["sources"] = [
        {**base, "id": "alpha", "name": "Alpha", "url": "https://alpha.example/feed", "section": "politics"},
        {**base, "id": "beta", "name": "Beta", "url": "https://beta.example/feed", "section": "tech"},
    ]
    for group in config["papers"].values():
        group["enabled"] = False
    return config


class FakeClient:
    """Answers by URL substring. A value that is an exception is raised instead."""

    def __init__(self, routes: dict[str, bytes | Exception]):
        self.routes = routes
        self.requested: list[str] = []

    def get(self, url: str) -> bytes:
        self.requested.append(url)
        for needle, answer in self.routes.items():
            if needle in url:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise FetchError(f"no fake route for {url}")


def make_item(
    title: str,
    source: str = "Alpha",
    *,
    section: str = "politics",
    hours_ago: float | None = 1,
    link: str | None = None,
    source_id: str | None = None,
    summary: str = "",
) -> Item:
    return Item(
        title=title,
        link=link or f"https://{source.lower()}.example/{abs(hash(title))}",
        source_id=source_id or source.lower(),
        source=source,
        section=section,
        language="en",
        paywall="free",
        published=None if hours_ago is None else NOW - timedelta(hours=hours_ago),
        summary=summary,
    )
