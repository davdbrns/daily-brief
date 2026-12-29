from dailybrief.select import select_news

from .conftest import NOW, make_item


def setup(config, names=("Alpha", "Beta", "Gamma", "Delta")):
    base = config["sources"][0]
    config["sources"] = [{**base, "id": n.lower(), "name": n} for n in names]
    return config


def all_titles(result):
    return [s.lead.title for _, chosen in result["sections"] for s in chosen]


def test_multi_source_story_ranks_above_newer_single_source(config):
    setup(config)
    config["edition"]["front_page"]["size"] = 0
    items = [
        make_item("Fresh minor news item today", "Gamma", hours_ago=0.5),
        make_item("Election result confirmed by commission", "Alpha", hours_ago=5),
        make_item("Commission confirms election result", "Beta", hours_ago=4),
    ]
    politics = select_news(items, config, {}, NOW)["sections"][0][1]
    assert politics[0].lead.title == "Election result confirmed by commission"
    assert politics[0].reason == "reported by 2 sources"
    assert politics[1].reason == "newest in section"


def test_front_page_takes_biggest_stories_and_they_do_not_repeat(config):
    setup(config)
    items = [
        make_item("Election result confirmed by commission", "Alpha", hours_ago=5),
        make_item("Commission confirms election result", "Beta", hours_ago=4),
        make_item("Bakery wins regional prize", "Gamma", hours_ago=1),
        make_item("Bridge repairs start Monday", "Delta", hours_ago=2),
        make_item("Chip maker unveils processor", "Alpha", section="tech", hours_ago=3),
    ]
    result = select_news(items, config, {}, NOW)
    front = [s.lead.title for s in result["front"]]
    assert front[0] == "Election result confirmed by commission"
    assert result["front"][0].reason == "front page: reported by 2 sources"
    assert not set(front) & set(all_titles(result))


def test_front_page_ignores_sections_marked_off(config):
    setup(config)
    items = [make_item("Telescope finds water on exoplanet", "Alpha", section="research", hours_ago=1)]
    result = select_news(items, config, {}, NOW)
    assert result["front"] == []
    assert all_titles(result) == ["Telescope finds water on exoplanet"]


def test_one_source_cannot_fill_a_section(config):
    setup(config)
    config["edition"]["front_page"]["size"] = 0
    titles = ["Rivers flood valley", "Mountains close roads", "Lakes freeze early", "Forests burn north"]
    items = [make_item(t, "Alpha", hours_ago=h) for h, t in enumerate(titles, 1)]
    items.append(make_item("Beta headline", "Beta", hours_ago=9))
    result = select_news(items, config, {}, NOW)
    politics = result["sections"][0][1]
    assert [s.lead.source for s in politics] == ["Alpha", "Alpha", "Beta"]
    assert "source limit" in politics[2].reason or politics[2].reason.startswith("newest from Beta")
    assert sum(1 for d in result["left_out"] if d["reason"].startswith("source limit")) == 2


def test_section_limit_and_left_out_reason(config):
    setup(config)
    config["edition"]["front_page"]["size"] = 0
    config["sections"][0]["limit"] = 1
    items = [
        make_item("First story about rivers", "Alpha", hours_ago=1),
        make_item("Second story about mountains", "Beta", hours_ago=2),
    ]
    result = select_news(items, config, {}, NOW)
    assert [d["reason"] for d in result["left_out"]] == ["section full"]


def test_old_and_already_published_items_are_left_out(config):
    setup(config)
    old = make_item("Yesterday's news", "Alpha", hours_ago=30)
    repeat = make_item("Already shown", "Beta", link="https://beta.example/shown")
    result = select_news([old, repeat], config, {"https://beta.example/shown": "2026-12-28"}, NOW)
    reasons = sorted(d["reason"] for d in result["left_out"])
    assert reasons == ["already in the edition of 2026-12-28", "older than the 24-hour window"]


def test_items_without_time_are_kept_and_ranked_last(config):
    setup(config)
    config["edition"]["front_page"]["size"] = 0
    items = [
        make_item("Undated report on harbours", "Alpha", hours_ago=None),
        make_item("Dated report on airports", "Beta", hours_ago=3),
    ]
    politics = select_news(items, config, {}, NOW)["sections"][0][1]
    assert [s.lead.title for s in politics] == ["Dated report on airports", "Undated report on harbours"]
    assert politics[1].reason == "time not provided, ranked last"
