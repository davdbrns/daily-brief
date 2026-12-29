import pytest
import yaml

from dailybrief.__main__ import changed_sources
from dailybrief.config import ConfigError, load_config, problems


def test_shipped_config_is_valid(config):
    assert problems(config) == []


def test_defaults_match_the_spec(config):
    limits = {s["id"]: s["limit"] for s in config["sections"]}
    assert limits == {"politics": 5, "business": 4, "tech": 4, "startups": 3, "research": 2}
    assert config["edition"]["front_page"]["size"] == 3
    assert config["papers"]["rising"]["weekdays"] == ["monday"]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda c: c["sections"][0].update(limit=-1), "sections/0/limit"),
        (lambda c: c["sources"][0].pop("paywall"), "'paywall' is a required property"),
        (lambda c: c["sources"][0].update(url="file:///etc/passwd"), "sources/0/url"),
        (lambda c: c["sources"][0].update(section="sports"), "section 'sports' is not defined"),
        (lambda c: c["sources"].append(dict(c["sources"][0])), "duplicate id"),
        (lambda c: c.update(unknown=1), "Additional properties"),
        (lambda c: c["keywords"].update(boosted=["AI"], muted=["ai"]), "both boosted and muted"),
        (lambda c: c["edition"].update(teaser_max_chars=500), "teaser_max_chars"),
    ],
)
def test_invalid_configs_are_rejected(config, change, expected):
    change(config)
    found = problems(config)
    assert any(expected in p for p in found), found


def test_load_config_raises_with_all_problems(tmp_path, config):
    config["sections"][0]["limit"] = -1
    config["sources"][0]["language"] = "German"
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    with pytest.raises(ConfigError) as err:
        load_config(path)
    assert len(err.value.problems) == 2


def test_changed_sources_finds_new_and_edited(config, monkeypatch):
    old = {"sources": [dict(s) for s in config["sources"][:3]]}
    old["sources"][1]["url"] = "https://old.example/feed"
    monkeypatch.setattr("dailybrief.__main__.git", lambda *a: yaml.safe_dump(old))
    changed = {s["id"] for s in changed_sources(config, "HEAD~1")}
    assert config["sources"][1]["id"] in changed and config["sources"][0]["id"] not in changed
    assert config["sources"][-1]["id"] in changed  # new
