"""Targeted news search via Google News RSS (free, no key). Much less noisy than the Yahoo feed."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import httpx

_RSS = "https://news.google.com/rss/search"
_HEADERS = {"User-Agent": "Mozilla/5.0 (invagent personal research tool)"}


def search_news(query: str, limit: int = 15, days: int = 30, lang: str = "en-US", region: str = "US") -> list[dict]:
    """Headlines matching a query, newest first. Use quotes in the query for exact phrases."""
    q = f"{query} when:{days}d"
    params = {"q": q, "hl": lang, "gl": region, "ceid": f"{region}:{lang.split('-')[0]}"}
    try:
        r = httpx.get(_RSS, params=params, headers=_HEADERS, timeout=20, follow_redirects=True)
        r.raise_for_status()
        root = ET.fromstring(r.content)
    except Exception as e:  # noqa: BLE001
        return [{"error": f"news search failed for '{query}': {e}"}]

    out = []
    for item in root.iter("item"):
        title = item.findtext("title") or ""
        source = item.find("source")
        pub = item.findtext("pubDate")
        try:
            pub_iso = parsedate_to_datetime(pub).isoformat() if pub else None
        except Exception:  # noqa: BLE001
            pub_iso = pub
        out.append({
            "title": title,
            "source": source.text if source is not None else None,
            "published": pub_iso,
            "url": item.findtext("link"),
        })
        if len(out) >= limit:
            break
    return out
