from dailybrief.select import cluster

from .conftest import make_item


def sources(config, *names):
    base = config["sources"][0]
    config["sources"] = [{**base, "id": n.lower(), "name": n} for n in names]
    return config


def test_same_url_with_tracking_params_is_one_story(config):
    sources(config, "Alpha", "Beta")
    a = make_item("Budget passes", "Alpha", link="https://x.example/budget?utm_source=rss")
    b = make_item("Totally different words here", "Beta", link="http://www.x.example/budget/")
    stories, dropped = cluster([a, b], config)
    assert len(stories) == 1 and stories[0].coverage == 2
    assert dropped[0]["reason"].startswith("duplicate of")


def test_similar_titles_merge_and_keep_every_link(config):
    sources(config, "Alpha", "Beta", "Gamma")
    items = [
        make_item("Parliament approves climate budget after long debate", "Beta"),
        make_item("Climate budget approved by parliament", "Alpha"),
        make_item("Football club wins the cup", "Gamma"),
    ]
    stories, _ = cluster(items, config)
    assert len(stories) == 2
    climate = next(s for s in stories if s.coverage == 2)
    assert climate.lead.source == "Alpha"  # first-listed source provides the headline
    assert {i.link for i in climate.items} == {items[0].link, items[1].link}


def test_two_feeds_of_one_outlet_count_once(config):
    sources(config, "Alpha", "Beta")
    a = make_item("Rail strike stops trains across the country", "Alpha", source_id="alpha")
    b = make_item("Rail strike stops trains in the country", "Alpha", source_id="beta")
    stories, _ = cluster([a, b], config)
    assert len(stories) == 1 and stories[0].coverage == 1


def test_different_stories_with_few_shared_words_stay_apart(config):
    sources(config, "Alpha", "Beta")
    stories, _ = cluster(
        [make_item("Germany wins handball final", "Alpha"), make_item("Germany raises pension age", "Beta")],
        config,
    )
    assert len(stories) == 2
