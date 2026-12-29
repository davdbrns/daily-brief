"""Text helpers: HTML stripping, URL normalization, headline tokens and keyword matching."""

from __future__ import annotations

import html
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = re.compile(
    r"^(utm_.*|at_.*|fbclid|gclid|mc_[a-z]+|ref|ref_src|wt_mc|ocid|cmpid|partner|xtor|__twitter_impression)$", re.I
)

# Short function words in English and German that carry no topic.
STOPWORDS = frozenset(
    """
    the and for with from that this was were are has have had will would into over after about than their
    they them its his her who what when where why how not but all new says say said more most out off
    der die das und mit von für auf ist sind wird werden nach über bei wie den dem des ein eine einer eines
    auch noch nicht als aus vor zum zur hat haben sich sie wir ihr was wer wann warum mehr neue neuer
    """.split()
)


def clean_text(value: str | None) -> str:
    """Turn feed HTML into plain text: tags removed, entities decoded, whitespace collapsed."""
    if not value:
        return ""
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", value)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C" or ch in "\n\t")
    return re.sub(r"\s+", " ", text).strip()


def truncate(text: str, limit: int) -> str:
    """Cut at a word boundary and add an ellipsis; the result never exceeds limit."""
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:-–")
    return cut + "…"


def safe_url(value: str | None) -> str | None:
    """Return the URL only if it is absolute http(s)."""
    if not value:
        return None
    value = value.strip()
    parts = urlsplit(value)
    if parts.scheme in ("http", "https") and parts.netloc:
        return value
    return None


def normalize_url(url: str) -> str:
    """Comparable form of a URL: https, no www., no tracking parameters, fragment or trailing slash."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query) if not TRACKING_PARAMS.match(k)))
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(("https", host, path, query, ""))


def title_tokens(title: str) -> frozenset[str]:
    """Meaningful words of a headline, folded and crudely stemmed (first six letters)."""
    words = re.findall(r"\w+", title.casefold())
    return frozenset(w[:6] for w in words if len(w) >= 3 and w not in STOPWORDS and not w.isdigit())


def similar_titles(a: frozenset[str], b: frozenset[str], overlap: float, min_shared: int) -> bool:
    if not a or not b:
        return False
    shared = len(a & b)
    return shared >= min_shared and shared / min(len(a), len(b)) >= overlap


class KeywordMatcher:
    """Whole-word, case-insensitive matching that works for German and English (Unicode word boundaries)."""

    def __init__(self, keywords: list[str]):
        self.patterns = [
            (kw, re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, kw.split())) + r"(?!\w)", re.IGNORECASE))
            for kw in keywords
            if kw.strip()
        ]

    def first_match(self, *texts: str) -> str | None:
        joined = " \n ".join(t for t in texts if t)
        for keyword, pattern in self.patterns:
            if pattern.search(joined):
                return keyword
        return None
