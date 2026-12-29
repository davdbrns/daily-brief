"""Papers: My field (arXiv), Trending in CS (Hugging Face + Hacker News) and Rising in CS (Semantic Scholar).

Scores only describe attention on one platform. Nothing here claims a paper is important or peer reviewed.
"""

from __future__ import annotations

import calendar
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import feedparser

from .http import FetchError, HttpClient
from .status import SourceReport
from .text import clean_text

ARXIV_API = "https://export.arxiv.org/api/query"
HF_API = "https://huggingface.co/api/daily_papers"
HN_API = "https://hn.algolia.com/api/v1/search"
S2_API = "https://api.semanticscholar.org/graph/v1/paper/search/bulk"

ARXIV_ID = re.compile(r"(?<![\w.])(\d{4}\.\d{4,5}|[a-z][a-z.-]*/\d{7})(?:v\d+)?(?![\w])", re.IGNORECASE)
ARXIV_URL = re.compile(r"arxiv\.org/(?:abs|pdf|html)/([^?#\s]+)", re.IGNORECASE)
DAYS_PER_MONTH = 30.44


@dataclass
class Paper:
    arxiv_id: str | None
    title: str
    authors: list[str]
    submitted: datetime | None
    category: str | None = None
    venue: str | None = None
    score: float | None = None
    score_source: str = ""
    reason: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def link(self) -> str | None:
        return f"https://arxiv.org/abs/{self.arxiv_id}" if self.arxiv_id else self.extra.get("link")

    @property
    def key(self) -> str:
        return self.arxiv_id or self.extra.get("link") or self.title.casefold()

    def to_dict(self, retrieved: datetime, tz) -> dict:
        return {
            "arxiv_id": self.arxiv_id,
            "title": self.title,
            "link": self.link,
            "authors": self.authors,
            "submitted": self.submitted.astimezone(tz).isoformat() if self.submitted else None,
            "category": self.category,
            "venue": self.venue,
            "preprint": self.arxiv_id is not None,
            "score": self.score,
            "score_source": self.score_source,
            "retrieved": retrieved.astimezone(tz).isoformat(timespec="seconds"),
            "reason": self.reason,
        }


def arxiv_id(text: str | None) -> str | None:
    """Extract a version-free arXiv ID from an ID or an arxiv.org URL."""
    if not text:
        return None
    url = ARXIV_URL.search(text)
    candidate = url.group(1).removesuffix(".pdf") if url else text
    match = ARXIV_ID.search(candidate)
    return match.group(1) if match else None


def parse_arxiv(data: bytes) -> dict[str, Paper]:
    feed = feedparser.parse(data)
    papers = {}
    for entry in feed.entries:
        pid = arxiv_id(entry.get("id"))
        if not pid:
            continue
        parsed = entry.get("published_parsed")
        papers[pid] = Paper(
            arxiv_id=pid,
            title=clean_text(entry.get("title")),
            authors=[clean_text(a.get("name")) for a in entry.get("authors", []) if a.get("name")],
            submitted=datetime.fromtimestamp(calendar.timegm(parsed), tz=UTC) if parsed else None,
            category=(entry.get("arxiv_primary_category") or {}).get("term"),
        )
    return papers


def arxiv_lookup(client: HttpClient, ids: list[str]) -> dict[str, Paper]:
    if not ids:
        return {}
    query = urlencode({"id_list": ",".join(ids), "max_results": len(ids)})
    return parse_arxiv(client.get(f"{ARXIV_API}?{query}"))


# ---------- My field ----------


def fetch_my_field(client: HttpClient, settings: dict, now: datetime) -> list[Paper]:
    start = now - timedelta(days=settings["window_days"])
    found: dict[str, Paper] = {}
    errors = []
    for q in settings["queries"]:
        search = f"({q['query']}) AND submittedDate:[{start:%Y%m%d%H%M} TO {now:%Y%m%d%H%M}]"
        url = f"{ARXIV_API}?" + urlencode(
            {"search_query": search, "sortBy": "submittedDate", "sortOrder": "descending", "max_results": 50}
        )
        try:
            results = parse_arxiv(client.get(url))
        except FetchError as exc:
            errors.append(f"{q['label']}: {exc}")
            continue
        for pid, paper in results.items():
            paper = found.setdefault(pid, paper)
            paper.extra.setdefault("matches", []).append(q["label"])
    if errors and len(errors) == len(settings["queries"]):
        raise FetchError("; ".join(errors))
    papers = sorted(found.values(), key=lambda p: p.submitted or datetime.min.replace(tzinfo=UTC), reverse=True)
    for p in papers:
        p.score_source = "arXiv query match, no score"
        p.reason = "matches " + "; ".join(f"“{m}”" for m in p.extra["matches"])
    return papers


# ---------- Trending in CS ----------


def parse_hf(data: bytes, since: datetime) -> dict[str, tuple[int, dict]]:
    upvotes: dict[str, tuple[int, dict]] = {}
    for entry in json.loads(data):
        paper = entry.get("paper") or {}
        pid = arxiv_id(paper.get("id"))
        published = entry.get("publishedAt") or paper.get("submittedOnDailyAt") or ""
        try:
            day = datetime.fromisoformat(published.replace("Z", "+00:00"))
        except ValueError:
            continue
        if not pid or day < since:
            continue
        votes = int(paper.get("upvotes") or 0)
        if pid not in upvotes or votes > upvotes[pid][0]:
            upvotes[pid] = (votes, paper)
    return upvotes


def parse_hn_arxiv(data: bytes) -> dict[str, tuple[int, str]]:
    points: dict[str, tuple[int, str]] = {}
    for hit in json.loads(data).get("hits", []):
        pid = arxiv_id(hit.get("url"))
        if pid and (pid not in points or hit.get("points", 0) > points[pid][0]):
            points[pid] = (int(hit.get("points") or 0), clean_text(hit.get("title")))
    return points


def normalized(scores: dict[str, int]) -> dict[str, float]:
    top = max(scores.values(), default=0)
    return {k: (v / top if top else 0.0) for k, v in scores.items()}


def fetch_trending(client: HttpClient, settings: dict, now: datetime, report: SourceReport) -> list[Paper]:
    since = now - timedelta(days=settings["window_days"])
    hf: dict[str, tuple[int, dict]] = {}
    hn: dict[str, tuple[int, str]] = {}
    try:
        hf = parse_hf(client.get(f"{HF_API}?limit=100"), since)
        report.success("huggingface-papers", "Hugging Face Daily Papers", len(hf))
    except (FetchError, ValueError) as exc:
        report.failure("huggingface-papers", "Hugging Face Daily Papers", str(exc))
    try:
        query = {
            "query": "arxiv.org",
            "restrictSearchableAttributes": "url",
            "tags": "story",
            "numericFilters": f"created_at_i>{int(since.timestamp())},points>={settings['hn_min_points']}",
            "hitsPerPage": 200,
        }
        hn = parse_hn_arxiv(client.get(f"{HN_API}?{urlencode(query)}"))
        report.success("hackernews-arxiv", "Hacker News (arXiv links)", len(hn))
    except (FetchError, ValueError) as exc:
        report.failure("hackernews-arxiv", "Hacker News (arXiv links)", str(exc))

    hf_norm = normalized({k: v[0] for k, v in hf.items()})
    hn_norm = normalized({k: v[0] for k, v in hn.items()})
    combined = {}
    for pid in hf_norm.keys() | hn_norm.keys():
        both = pid in hf_norm and pid in hn_norm
        combined[pid] = hf_norm.get(pid, 0) + hn_norm.get(pid, 0) + (settings["found_in_both_bonus"] if both else 0)
    ranked = sorted(combined, key=combined.get, reverse=True)[:40]

    meta = _lookup_quietly(client, ranked, report)
    papers = []
    for pid in ranked:
        hf_paper = hf.get(pid, (0, {}))[1]
        paper = meta.get(pid) or Paper(
            arxiv_id=pid,
            title=clean_text(hf_paper.get("title")) or hn.get(pid, (0, pid))[1],
            authors=[clean_text(a.get("name")) for a in hf_paper.get("authors", []) if a.get("name")],
            submitted=None,
        )
        parts = []
        if pid in hf:
            parts.append(f"Hugging Face {hf[pid][0]} upvotes → {hf_norm[pid]:.2f}")
        if pid in hn:
            parts.append(f"Hacker News {hn[pid][0]} points → {hn_norm[pid]:.2f}")
        if pid in hf and pid in hn:
            parts.append(f"+{settings['found_in_both_bonus']} found in both")
        paper.score = round(combined[pid], 2)
        paper.score_source = "normalized attention: " + ", ".join(parts)
        paper.reason = "trending on " + " and ".join(
            name for name, src in (("Hugging Face", hf), ("Hacker News", hn)) if pid in src
        )
        papers.append(paper)
    return papers


def _lookup_quietly(client: HttpClient, ids: list[str], report: SourceReport) -> dict[str, Paper]:
    """arXiv metadata gives categories and dates; without it papers still show, with fewer details."""
    try:
        return arxiv_lookup(client, ids)
    except FetchError as exc:
        report.failure("arxiv-lookup", "arXiv API (metadata lookup)", str(exc))
        return {}


# ---------- Rising in CS ----------


def parse_s2(data: bytes, settings: dict, now: datetime) -> list[Paper]:
    papers = []
    for record in json.loads(data).get("data", []):
        pid = arxiv_id((record.get("externalIds") or {}).get("ArXiv"))
        if settings["require_arxiv"] and not pid:
            continue
        try:
            published = datetime.fromisoformat(record.get("publicationDate") or "").replace(tzinfo=UTC)
        except ValueError:
            continue
        age = (now - published).days
        citations = int(record.get("citationCount") or 0)
        if not settings["min_age_days"] <= age <= settings["max_age_days"] or citations < settings["min_citations"]:
            continue
        per_month = citations / max(age / DAYS_PER_MONTH, 1)
        paper = Paper(
            arxiv_id=pid,
            title=clean_text(record.get("title")),
            authors=[clean_text(a.get("name")) for a in record.get("authors", []) if a.get("name")],
            submitted=published,
            venue=clean_text(record.get("venue")) or None,
            score=round(per_month, 1),
            score_source=f"Semantic Scholar: {citations} citations in {age} days",
            reason=f"{per_month:.1f} citations per month",
        )
        if not pid:
            paper.extra["link"] = f"https://www.semanticscholar.org/paper/{record.get('paperId')}"
        papers.append(paper)
    return sorted(papers, key=lambda p: p.score or 0, reverse=True)


def fetch_rising(client: HttpClient, settings: dict, now: datetime, report: SourceReport) -> list[Paper]:
    newest = (now - timedelta(days=settings["min_age_days"])).date()
    oldest = (now - timedelta(days=settings["max_age_days"])).date()
    query = {
        "fieldsOfStudy": "Computer Science",
        "publicationDateOrYear": f"{oldest}:{newest}",
        "minCitationCount": settings["min_citations"],
        "sort": "citationCount:desc",
        "fields": "title,externalIds,publicationDate,citationCount,venue,authors",
    }
    papers = parse_s2(client.get(f"{S2_API}?{urlencode(query)}"), settings, now)[:40]
    meta = _lookup_quietly(client, [p.arxiv_id for p in papers if p.arxiv_id], report)
    for paper in papers:
        if paper.arxiv_id in meta:
            paper.category = meta[paper.arxiv_id].category
    return papers


# ---------- Picking ----------


def pick(papers: list[Paper], limit: int, used: set[str], max_per_category: int | None) -> list[Paper]:
    """Take papers in order, skipping ones already used; optionally one per primary category."""
    chosen: list[Paper] = []
    per_category: dict[str, int] = {}
    for paper in papers:
        if len(chosen) == limit:
            break
        if paper.key in used:
            continue
        if max_per_category:
            group = paper.category or paper.venue or "Other"
            if per_category.get(group, 0) >= max_per_category:
                continue
            per_category[group] = per_category.get(group, 0) + 1
        used.add(paper.key)
        chosen.append(paper)
    return chosen
