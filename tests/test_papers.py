from datetime import timedelta

import pytest

from dailybrief import papers as P
from dailybrief.edition import gather_papers
from dailybrief.http import FetchError
from dailybrief.status import SourceReport

from .conftest import NOW, FakeClient, fixture


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2612.00001", "2612.00001"),
        ("2612.00001v3", "2612.00001"),
        ("http://arxiv.org/abs/2612.00001v2", "2612.00001"),
        ("https://arxiv.org/pdf/2612.00013.pdf", "2612.00013"),
        ("https://arxiv.org/html/2612.00013v1#sec2", "2612.00013"),
        ("https://arxiv.org/abs/cs/0101001v1", "cs/0101001"),
        ("https://example.com/2612.00001", "2612.00001"),
        ("no id here", None),
    ],
)
def test_arxiv_ids_ignore_versions(text, expected):
    assert P.arxiv_id(text) == expected


def test_parse_arxiv_reads_category_authors_and_date():
    papers = P.parse_arxiv(fixture("arxiv.xml"))
    paper = papers["2612.00001"]
    assert paper.category == "cs.RO" and paper.authors == ["Ada Example", "Ben Sample"]
    assert papers["2612.00002"].title == "Multi-Agent SLAM with Sparse Maps"


def test_trending_normalizes_per_source_and_boosts_papers_in_both(config):
    settings = config["papers"]["trending"]
    client = FakeClient(
        {
            "huggingface.co": fixture("hf.json"),
            "hn.algolia.com": fixture("hn_arxiv.json"),
            "export.arxiv.org": FetchError("HTTP 503"),  # metadata lookup failing is not fatal
        }
    )
    report = SourceReport()
    papers = P.fetch_trending(client, settings, NOW, report)
    scores = {p.arxiv_id: p.score for p in papers}
    # B: HF 40/80 = 0.5, HN 300/300 = 1.0, +0.5 bonus
    assert scores["2612.00011"] == 2.0 and papers[0].arxiv_id == "2612.00011"
    assert scores["2612.00010"] == 1.0 and scores["2612.00013"] == 0.5
    assert "2611.00099" not in scores  # outside the 14-day window
    assert "found in both" in papers[0].score_source
    assert "arxiv-lookup" in report.failed and "huggingface-papers" in report.ok


def test_rising_ranks_by_citations_per_month_and_filters(config):
    settings = config["papers"]["rising"]
    papers = P.parse_s2(fixture("s2.json"), settings, NOW)
    assert [p.title for p in papers] == ["Fast Riser", "Slow Riser"]  # no arXiv ID and too new are dropped
    assert papers[0].score > papers[1].score
    assert papers[0].score_source.startswith("Semantic Scholar: 120 citations")


def test_one_paper_per_category_and_used_papers_skipped():
    a = P.Paper("1", "A", [], None, category="cs.CV")
    b = P.Paper("2", "B", [], None, category="cs.CV")
    c = P.Paper("3", "C", [], None, category=None, venue=None)
    d = P.Paper("4", "D", [], None, category="cs.RO")
    assert [p.title for p in P.pick([a, b, c, d], 3, {"4"}, 1)] == ["A", "C"]


def test_a_paper_in_several_groups_is_shown_once_under_my_field(config):
    config["papers"]["rising"]["enabled"] = False
    client = FakeClient(
        {
            "search_query": fixture("arxiv.xml"),
            "id_list": fixture("arxiv.xml"),
            "huggingface.co": b'[{"publishedAt": "2026-12-28T00:00:00Z", "paper": {"id": "2612.00001", "upvotes": 9}}]',
            "hn.algolia.com": b'{"hits": []}',
        }
    )
    groups = gather_papers(client, config, NOW, {}, SourceReport())
    ids = {g["id"]: [p["arxiv_id"] for p in g["papers"]] for g in groups}
    assert "2612.00001" in ids["my_field"] and "2612.00001" not in ids["trending"]
    paper = groups[0]["papers"][0]
    assert paper["preprint"] is True and paper["retrieved"].startswith("2026-12-29T07:00")


def test_rising_only_on_configured_weekdays(config):
    config["papers"]["my_field"]["enabled"] = config["papers"]["trending"]["enabled"] = False
    groups = gather_papers(FakeClient({}), config, NOW, {}, SourceReport())  # NOW is a Tuesday
    assert groups == [{"id": "rising", "title": "Rising in CS", "note": "Appears on Monday only.", "papers": []}]
    monday = NOW - timedelta(days=1)
    groups = gather_papers(FakeClient({"semanticscholar": FetchError("HTTP 429")}), config, monday, {}, SourceReport())
    assert groups[0]["note"].startswith("Skipped: Semantic Scholar unavailable (HTTP 429)")
