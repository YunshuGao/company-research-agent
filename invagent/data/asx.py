"""ASX company announcements via the Markit Digital research API that powers asx.com.au (no key required)."""

from __future__ import annotations

import httpx

_BASE = "https://asx.api.markitdigital.com/asx-research/1.0/companies/{code}/announcements"
_PDF = "https://cdn-api.markitdigital.com/apiman-gateway/ASX/asx-research/1.0/file/{key}"
_PAGE = "https://www.asx.com.au/markets/trade-our-cash-market/announcements/{code}"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (invagent personal research tool)",
    "Accept": "application/json",
}


def get_announcements(asx_code: str, count: int = 20, market_sensitive_only: bool = False) -> list[dict]:
    """Recent announcements for an ASX code (e.g. 'CBA'). Filtering is done client-side."""
    code = asx_code.lower()
    # Over-fetch when filtering so we still return up to `count` sensitive items.
    fetch = count * 4 if market_sensitive_only else count
    try:
        r = httpx.get(_BASE.format(code=code), params={"count": fetch}, headers=_HEADERS,
                      timeout=20, follow_redirects=True)
        r.raise_for_status()
        items = (r.json().get("data") or {}).get("items") or []
    except Exception as e:  # noqa: BLE001 - surface the failure as data for the agent
        return [{"error": f"ASX fetch failed for {asx_code}: {e}"}]

    out = []
    for a in items:
        sensitive = bool(a.get("isPriceSensitive"))
        if market_sensitive_only and not sensitive:
            continue
        key = a.get("documentKey")
        out.append({
            "id": key,
            "date": a.get("date"),
            "headline": a.get("headline"),
            "type": a.get("announcementType"),
            "market_sensitive": sensitive,
            "pdf_url": _PDF.format(key=key) if key else None,
            "page_url": _PAGE.format(code=code),
        })
        if len(out) >= count:
            break
    return out
