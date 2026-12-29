"""Archive extras: monthly search files, left-out details and the config export for the website."""

import json
from datetime import timedelta

from dailybrief.__main__ import main
from dailybrief.edition import build, read_json

from .conftest import NOW, FakeClient, fixture


def test_search_is_split_by_month(small_config, tmp_path):
    for days in (0, 30):  # 2026-12-29 and 2026-11-29
        build(small_config, tmp_path, FakeClient({"example": fixture("rss2.xml")}), NOW - timedelta(days=days))
    index = read_json(tmp_path / "index.json")
    assert index["search_months"] == ["2026-11", "2026-12"]
    december = read_json(tmp_path / "search" / "2026-12.json")
    assert {i["date"] for i in december["items"]} == {"2026-12-29"}
    item = december["items"][0]
    for key in ("title", "link", "source", "source_id", "section", "published", "language", "paywall", "reason"):
        assert key in item, key


def test_search_entries_cover_every_story_shown(small_config, tmp_path):
    build(small_config, tmp_path, FakeClient({"example": fixture("rss2.xml")}), NOW)
    ed = read_json(tmp_path / "editions" / "2026-12-29.json")
    shown = {s["link"] for s in ed["front_page"]} | {s["link"] for sec in ed["sections"] for s in sec["stories"]}
    searchable = {i["link"] for i in read_json(tmp_path / "search" / "2026-12.json")["items"]}
    assert shown == searchable


def test_left_out_items_carry_full_metadata(small_config, tmp_path):
    small_config["sections"][0]["limit"] = 0  # force everything in politics out
    build(small_config, tmp_path, FakeClient({"example": fixture("rss2.xml")}), NOW)
    left = read_json(tmp_path / "candidates" / "2026-12-29.json")["left_out"]
    assert left
    for c in left:
        assert {"title", "link", "source", "published", "language", "paywall", "reason"} <= c.keys()


def test_export_config_writes_json_and_schema(tmp_path, capsys):
    assert main(["export-config", "--out", str(tmp_path)]) == 0
    exported = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert exported["config"]["sections"][0]["id"] == "politics"
    assert "commit" in exported
    assert json.loads((tmp_path / "config.schema.json").read_text(encoding="utf-8"))["title"]


def test_every_source_has_evidence_or_says_unknown(config):
    for source in config["sources"]:
        if "evidence" not in source:
            assert source["owner"] == "unknown" and source["funding"] == "unknown", source["id"]
