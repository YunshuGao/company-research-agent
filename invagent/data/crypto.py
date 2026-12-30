"""Crypto market data via CoinGecko's free API (no key; ~30 req/min)."""

from __future__ import annotations

import httpx

_BASE = "https://api.coingecko.com/api/v3"
_HEADERS = {"User-Agent": "invagent personal research tool", "Accept": "application/json"}


def get_markets(ids: list[str], vs: str = "usd") -> list[dict]:
    """Price, market cap, volume and 24h/7d/30d changes for a list of CoinGecko ids."""
    params = {
        "vs_currency": vs,
        "ids": ",".join(ids),
        "price_change_percentage": "24h,7d,30d,1y",
    }
    try:
        r = httpx.get(f"{_BASE}/coins/markets", params=params, headers=_HEADERS, timeout=20)
        r.raise_for_status()
        rows = r.json()
    except Exception as e:  # noqa: BLE001
        return [{"error": f"CoinGecko fetch failed: {e}"}]

    out = []
    for c in rows:
        out.append({
            "id": c.get("id"),
            "symbol": (c.get("symbol") or "").upper(),
            "name": c.get("name"),
            "price": c.get("current_price"),
            "market_cap": c.get("market_cap"),
            "market_cap_rank": c.get("market_cap_rank"),
            "volume_24h": c.get("total_volume"),
            "change_24h_pct": c.get("price_change_percentage_24h_in_currency"),
            "change_7d_pct": c.get("price_change_percentage_7d_in_currency"),
            "change_30d_pct": c.get("price_change_percentage_30d_in_currency"),
            "change_1y_pct": c.get("price_change_percentage_1y_in_currency"),
            "ath": c.get("ath"),
            "ath_change_pct": c.get("ath_change_percentage"),
            "circulating_supply": c.get("circulating_supply"),
            "max_supply": c.get("max_supply"),
        })
    return out


def get_coin_overview(coin_id: str) -> dict:
    """Description, links, categories and developer/community stats for one coin."""
    params = {
        "localization": "false", "tickers": "false", "market_data": "true",
        "community_data": "true", "developer_data": "true", "sparkline": "false",
    }
    try:
        r = httpx.get(f"{_BASE}/coins/{coin_id}", params=params, headers=_HEADERS, timeout=20)
        r.raise_for_status()
        c = r.json()
    except Exception as e:  # noqa: BLE001
        return {"error": f"CoinGecko fetch failed for {coin_id}: {e}"}

    md = c.get("market_data") or {}
    dev = c.get("developer_data") or {}
    return {
        "id": c.get("id"),
        "name": c.get("name"),
        "symbol": (c.get("symbol") or "").upper(),
        "categories": c.get("categories"),
        "description": ((c.get("description") or {}).get("en") or "")[:1500],
        "homepage": (c.get("links") or {}).get("homepage", [None])[0],
        "genesis_date": c.get("genesis_date"),
        "market_cap_usd": (md.get("market_cap") or {}).get("usd"),
        "fully_diluted_valuation_usd": (md.get("fully_diluted_valuation") or {}).get("usd"),
        "total_volume_usd": (md.get("total_volume") or {}).get("usd"),
        "circulating_supply": md.get("circulating_supply"),
        "total_supply": md.get("total_supply"),
        "max_supply": md.get("max_supply"),
        "developer": {
            "stars": dev.get("stars"),
            "forks": dev.get("forks"),
            "commits_4w": dev.get("commit_count_4_weeks"),
        },
        "sentiment_up_pct": c.get("sentiment_votes_up_percentage"),
    }
