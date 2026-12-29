from dailybrief.select import select_news
from dailybrief.text import KeywordMatcher

from .conftest import NOW, make_item


def test_whole_words_only_and_case_insensitive():
    m = KeywordMatcher(["AI"])
    assert m.first_match("New ai rules in the EU") == "AI"
    assert m.first_match("Paint shop opens in Spain") is None  # "ai" inside words never matches


def test_german_words_with_umlauts_and_phrases():
    m = KeywordMatcher(["Fußball", "künstliche Intelligenz"])
    assert m.first_match("FUSSBALL? Nein: fußball-Bundesliga startet") == "Fußball"
    assert m.first_match("Fußballer verletzt") is None  # whole word only
    assert m.first_match("Regeln für Künstliche   Intelligenz") == "künstliche Intelligenz"


def test_muted_items_are_hidden_with_reason(config):
    config["keywords"]["muted"] = ["football"]
    items = [make_item("Football: the derby ends 2-2"), make_item("Budget talks continue")]
    result = select_news(items, config, {}, NOW)
    assert [d["reason"] for d in result["left_out"]] == ["muted: football"]


def test_boost_raises_item_within_section_but_not_on_front_page(config):
    base = config["sources"][0]
    config["sources"] = [{**base, "id": n.lower(), "name": n} for n in ("Alpha", "Beta", "Gamma")]
    config["keywords"]["boosted"] = ["robotics"]
    config["edition"]["front_page"]["size"] = 1
    items = [
        make_item("Robotics lab opens in Munich", "Alpha", section="tech", hours_ago=10),
        make_item("Cloud outage hits users", "Beta", section="tech", hours_ago=1),
        make_item("Phone sales fall again", "Gamma", section="tech", hours_ago=2),
    ]
    result = select_news(items, config, {}, NOW)
    assert result["front"][0].lead.title == "Cloud outage hits users"  # newest; boost ignored
    tech = dict((s["id"], c) for s, c in result["sections"])["tech"]
    assert tech[0].lead.title == "Robotics lab opens in Munich"
    assert tech[0].reason.endswith("boosted: robotics")


def test_keyword_lists_start_empty(config):
    assert config["keywords"]["boosted"] == [] and config["keywords"]["muted"] == []
