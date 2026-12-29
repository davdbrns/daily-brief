"""Whole builds against fake sources: failed sources, frozen editions, archive index, candidates."""

import json
from datetime import timedelta

import pytest

from dailybrief.edition import AllSourcesFailed, build, read_json, rebuild_index
from dailybrief.http import FetchError

from .conftest import NOW, FakeClient, fixture


def editions(data_dir):
    return sorted(p.name for p in (data_dir / "editions").glob("*.json"))


def test_one_broken_source_never_stops_the_edition(small_config, tmp_path):
    client = FakeClient({"alpha.example": fixture("rss2.xml"), "beta.example": FetchError("HTTP 503")})
    assert build(small_config, tmp_path, client, NOW) == "created"
    ed = read_json(tmp_path / "editions" / "2026-12-29.json")
    assert ed["stats"]["sources_failed"] == [{"id": "beta", "name": "Beta", "error": "HTTP 503"}]
    assert ed["stats"]["sources_checked"] == 2
    status = read_json(tmp_path / "status.json")["sources"]
    assert status["alpha"]["last_error"] is None and status["beta"]["last_error"] == "HTTP 503"


def test_every_source_failing_publishes_nothing(small_config, tmp_path):
    client = FakeClient({"example": FetchError("HTTP 500")})
    with pytest.raises(AllSourcesFailed):
        build(small_config, tmp_path, client, NOW)
    assert not (tmp_path / "editions").exists() and not (tmp_path / "index.json").exists()


def test_failed_source_keeps_its_last_success(small_config, tmp_path):
    ok = FakeClient({"example": fixture("rss2.xml")})
    build(small_config, tmp_path, ok, NOW - timedelta(days=1))
    build(small_config, tmp_path, FakeClient({"alpha.example": fixture("rss2.xml")}), NOW)
    beta = read_json(tmp_path / "status.json")["sources"]["beta"]
    assert beta["last_success"].startswith("2026-12-28") and beta["last_error"]


def test_published_editions_are_frozen(small_config, tmp_path):
    build(small_config, tmp_path, FakeClient({"example": fixture("rss2.xml")}), NOW)
    path = tmp_path / "editions" / "2026-12-29.json"
    before = path.read_bytes()
    result = build(small_config, tmp_path, FakeClient({"example": fixture("atom.xml")}), NOW + timedelta(hours=1))
    assert result == "exists" and path.read_bytes() == before


def test_force_rebuild_adds_a_dated_note_and_keeps_the_number(small_config, tmp_path):
    build(small_config, tmp_path, FakeClient({"example": fixture("rss2.xml")}), NOW)
    later = NOW + timedelta(hours=2)
    assert build(small_config, tmp_path, FakeClient({"example": fixture("atom.xml")}), later, force=True) == "rebuilt"
    ed = read_json(tmp_path / "editions" / "2026-12-29.json")
    assert ed["edition_number"] == 1
    assert ed["first_created_at"].startswith("2026-12-29T07:00")
    assert len(ed["notes"]) == 1 and ed["notes"][0]["date"].startswith("2026-12-29T09:00")
    assert "manual run with the force option" in ed["notes"][0]["text"]


def test_items_from_earlier_editions_are_not_repeated(small_config, tmp_path):
    feed = fixture("rss2.xml")
    build(small_config, tmp_path, FakeClient({"example": feed}), NOW)
    build(small_config, tmp_path, FakeClient({"example": feed}), NOW + timedelta(hours=20))  # next morning
    second = read_json(tmp_path / "editions" / "2026-12-30.json")
    shown = second["front_page"] + [s for sec in second["sections"] for s in sec["stories"]]
    first = read_json(tmp_path / "editions" / "2026-12-29.json")
    first_links = {s["link"] for s in first["front_page"] + [s for sec in first["sections"] for s in sec["stories"]]}
    assert not {s["link"] for s in shown} & first_links
    reasons = [c["reason"] for c in read_json(tmp_path / "candidates" / "2026-12-30.json")["left_out"]]
    assert any(r.startswith("already in the edition of 2026-12-29") for r in reasons)


def test_archive_index_lists_existing_days_only(small_config, tmp_path):
    for days in (3, 1, 0):  # 2026-12-26, -28, -29; the 27th is missing and stays missing
        build(small_config, tmp_path, FakeClient({"example": fixture("rss2.xml")}), NOW - timedelta(days=days))
    index = read_json(tmp_path / "index.json")
    assert [e["date"] for e in index["editions"]] == ["2026-12-26", "2026-12-28", "2026-12-29"]
    assert [e["edition_number"] for e in index["editions"]] == [1, 2, 3]


def test_index_is_rebuilt_from_files(small_config, tmp_path):
    build(small_config, tmp_path, FakeClient({"example": fixture("rss2.xml")}), NOW)
    (tmp_path / "index.json").write_text("{}", encoding="utf-8")
    rebuild_index(tmp_path, NOW)
    assert [e["date"] for e in read_json(tmp_path / "index.json")["editions"]] == ["2026-12-29"]


def test_candidates_are_kept_14_days(small_config, tmp_path):
    old = tmp_path / "candidates" / "2026-12-01.json"
    old.parent.mkdir(parents=True)
    old.write_text(json.dumps({"left_out": []}), encoding="utf-8")
    build(small_config, tmp_path, FakeClient({"example": fixture("rss2.xml")}), NOW)
    assert not old.exists()
    assert (tmp_path / "candidates" / "2026-12-29.json").exists()


def test_edition_shape_for_the_frontend(small_config, tmp_path):
    build(small_config, tmp_path, FakeClient({"example": fixture("rss2.xml")}), NOW, commit="abc123")
    ed = read_json(tmp_path / "editions" / "2026-12-29.json")
    assert ed["config_commit"] == "abc123" and ed["created_at"] == "2026-12-29T07:00:00+01:00"
    story = ed["front_page"][0]
    for key in ("title", "link", "source", "published", "language", "paywall", "reason", "also"):
        assert key in story
    assert story["published"].endswith("+01:00")  # always Europe/Berlin
    assert ed["skim_minutes"] >= 1
    assert editions(tmp_path) == ["2026-12-29.json"]
