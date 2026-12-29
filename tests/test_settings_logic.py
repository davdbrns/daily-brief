"""The settings page's logic (site/js/configtools.js) must agree with the Python fetcher.

These tests run the JavaScript in Node.js. They are skipped when Node is not installed;
CI installs it, so they always run there.
"""

import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from dailybrief.config import load_schema, problems
from dailybrief.text import KeywordMatcher

NODE = shutil.which("node")
RUNNER = Path(__file__).parent / "js_runner.js"
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def js(fn: str, *args):
    result = subprocess.run(
        [NODE, str(RUNNER)],
        input=json.dumps({"fn": fn, "args": list(args)}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(result.stdout)


@pytest.fixture(scope="module")
def schema():
    return load_schema()


def schema_keywords(node) -> set[str]:
    found = set()
    if isinstance(node, dict):
        for key, value in node.items():
            found.add(key)
            if key == "properties":
                for child in value.values():
                    found |= schema_keywords(child)
            elif key in ("items", "additionalProperties"):
                found |= schema_keywords(value)
    return found


def test_the_js_validator_understands_every_keyword_in_the_schema(schema):
    used = {k for k in schema_keywords(schema) if not k.startswith("x-")}
    assert used <= set(js("SUPPORTED_KEYWORDS"))


def test_every_setting_has_a_title_and_an_explanation(schema):
    def walk(node, path):
        for key, child in node.get("properties", {}).items():
            assert child.get("title") and child.get("description"), f"{path}{key}"
            walk(child, f"{path}{key}.")
            if isinstance(child.get("items"), dict):
                walk(child["items"], f"{path}{key}[].")

    walk(schema, "")


def test_the_real_config_is_valid_in_both(config, schema):
    assert problems(config) == []
    assert js("validate", schema, config) == []


def _mutations():
    def set_path(*path_and_value):
        *path, value = path_and_value

        def apply(c):
            target = c
            for key in path[:-1]:
                target = target[key]
            if value is KeyError:
                del target[path[-1]]
            else:
                target[path[-1]] = value

        return apply

    return {
        "unknown setting": set_path("edition", "colour", "red"),
        "missing required": set_path("sources", 0, "url", KeyError),
        "wrong type": set_path("sections", 0, "limit", "five"),
        "float for integer": set_path("sections", 0, "limit", 2.5),
        "above maximum": set_path("edition", "teaser_max_chars", 500),
        "below minimum": set_path("http", "retries", -1),
        "bad pattern": set_path("sources", 0, "url", "ftp://example.org/feed"),
        "bad language": set_path("sources", 0, "language", "German"),
        "enum": set_path("sources", 0, "paywall", "sometimes"),
        "empty name": set_path("sources", 0, "name", ""),
        "repeated weekday": set_path("papers", "rising", "weekdays", ["monday", "monday"]),
        "no sources": set_path("sources", []),
        "duplicate source id": lambda c: c["sources"][1].update(id=c["sources"][0]["id"]),
        "duplicate section id": lambda c: c["sections"][1].update(id=c["sections"][0]["id"]),
        "unknown section": set_path("sources", 2, "section", "sport"),
        "ages reversed": set_path("papers", "rising", "min_age_days", 400),
        "boosted and muted": lambda c: c["keywords"].update(boosted=["KI"], muted=["ki"]),
        "host interval type": set_path("http", "host_intervals", "example.org", "slow"),
    }


@pytest.mark.parametrize("name", list(_mutations()))
def test_both_reject_the_same_broken_configs(config, schema, name):
    broken = copy.deepcopy(config)
    _mutations()[name](broken)
    assert problems(broken), "Python accepted it"
    assert js("validate", schema, broken), "JavaScript accepted it"


def test_yaml_from_the_settings_page_loads_back_unchanged(config, schema):
    assert yaml.safe_load(js("toYaml", schema, config)) == config


def test_yaml_quotes_tricky_text(config, schema):
    tricky = copy.deepcopy(config)
    tricky["sources"][0].update(
        name="yes", owner="Owner: Inc. # not a comment", evidence="https://example.org/a?b=1&c=%20#frag"
    )
    tricky["sections"][0]["title"] = "1.0"
    tricky["keywords"]["boosted"] = ["Künstliche Intelligenz", "a, b", "null", "[x]", "“quoted”", "on"]
    tricky["keywords"]["muted"] = ["x" * 60, "y" * 60]  # too long for one line: block list
    tricky["http"]["host_intervals"] = {}
    tricky["http"]["user_agent"] = 'Bot "1.0" \\ with backslash\nand newline'
    assert yaml.safe_load(js("toYaml", schema, tricky)) == tricky


@pytest.mark.parametrize(
    ("keywords", "text"),
    [
        (["AI"], "AI rules agreed in Brussels"),
        (["AI"], "Said the chair"),
        (["KI"], "Neue KI-Regeln für Europa"),
        (["Übernahme"], "Die übernahme ist geplatzt"),
        (["Übernahme"], "Übernahmeangebot abgelehnt"),
        (["machine learning"], "A machine   learning model"),
        (["c++"], "Why C++ still matters"),
        (["Tesla", "Musk"], "Musk sells shares"),
        (["fußball"], "FUSSBALL heute"),
        (["SLAM"], "Gaussian-SLAM for robots"),
        (["data"], "metadata only"),
    ],
)
def test_keyword_matching_is_the_same_as_the_fetcher(keywords, text):
    assert js("firstMatch", keywords, text) == KeywordMatcher(keywords).first_match(text)


def test_estimate_counts_full_sections_teasers_and_papers(config):
    e = js("estimate", config)
    sections = sum(s["limit"] for s in config["sections"])
    assert e["stories"] == config["edition"]["front_page"]["size"] + sections
    assert e["risingDays"] == ["monday"]
    assert e["withRising"] >= e["minutes"] >= 1


def test_change_summary_names_what_changed(config, schema):
    after = copy.deepcopy(config)
    after["sources"][0]["enabled"] = False
    after["keywords"]["muted"] = ["Fußball"]
    after["sources"].append({**after["sources"][1], "id": "new-feed", "name": "New Feed"})
    texts = [c["text"] for c in js("diff", schema, config, after)]
    name = config["sources"][0]["name"]
    assert f"Sources › {name} › Enabled: yes → no" in texts
    assert "Keywords › Muted keywords: added “Fußball”" in texts
    assert "Sources: added “New Feed”" in texts
    assert js("diff", schema, config, config) == []


def test_reset_to_defaults_keeps_your_lists(config, schema):
    changed = copy.deepcopy(config)
    changed["keywords"]["boosted"] = ["SLAM"]
    changed["edition"]["front_page"]["size"] = 5
    reset = js("applyDefaults", schema, changed)
    assert reset["keywords"]["boosted"] == []
    assert reset["edition"]["front_page"]["size"] == 3
    assert reset["sources"] == config["sources"]
    assert problems(reset) == []


def test_a_new_source_starts_with_safe_defaults(config, schema):
    item = js("newItem", schema["properties"]["sources"]["items"], {"sections": ["politics"]})
    assert item["section"] == "politics"
    assert item["enabled"] is True
    assert item["teaser_allowed"] is False
    assert item["owner"] == "unknown" and item["funding"] == "unknown"
    assert item["url"] == ""  # never filled in for you
