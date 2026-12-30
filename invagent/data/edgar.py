"""SEC EDGAR: recent filings and XBRL company facts (free, requires a User-Agent)."""

from __future__ import annotations

import json
import time
from functools import lru_cache

import httpx

from invagent.config import DATA_DIR, EDGAR_USER_AGENT

_HEADERS = {"User-Agent": EDGAR_USER_AGENT, "Accept-Encoding": "gzip, deflate"}
_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
_TICKER_CACHE = DATA_DIR / "sec_tickers.json"

# Default excludes insider Form 4 (very noisy for large caps); pass forms={"4"} to see them.
INTERESTING_FORMS = {"10-K", "10-Q", "8-K", "20-F", "6-K", "S-1", "S-1/A", "424B4", "DEF 14A", "SC 13D", "SC 13G"}


_CACHE_MAX_AGE_S = 24 * 3600  # new listings (IPOs) appear in the SEC file daily


def _download_tickers() -> dict:
    r = httpx.get(_TICKERS_URL, headers=_HEADERS, timeout=30)
    r.raise_for_status()
    raw = r.json()
    _TICKER_CACHE.write_text(json.dumps(raw), encoding="utf-8")
    return raw


@lru_cache(maxsize=1)
def _ticker_map() -> dict[str, dict]:
    fresh = _TICKER_CACHE.exists() and (time.time() - _TICKER_CACHE.stat().st_mtime) < _CACHE_MAX_AGE_S
    raw = json.loads(_TICKER_CACHE.read_text(encoding="utf-8")) if fresh else _download_tickers()
    return {v["ticker"].upper(): v for v in raw.values()}


def ticker_to_cik(ticker: str) -> str | None:
    entry = _ticker_map().get(ticker.upper())
    if entry is None:
        # A ticker missing from a cached copy may be a brand-new listing: refresh once.
        _ticker_map.cache_clear()
        _download_tickers()
        entry = _ticker_map().get(ticker.upper())
    return f"{int(entry['cik_str']):010d}" if entry else None


def get_filings(ticker: str, limit: int = 15, forms: set[str] | None = None) -> list[dict]:
    """Most recent filings for a US ticker, filtered to interesting form types."""
    cik = ticker_to_cik(ticker)
    if not cik:
        return [{"error": f"no CIK found for {ticker}"}]
    try:
        r = httpx.get(_SUBMISSIONS_URL.format(cik=cik), headers=_HEADERS, timeout=30)
        r.raise_for_status()
        sub = r.json()
    except Exception as e:  # noqa: BLE001
        return [{"error": f"EDGAR fetch failed for {ticker}: {e}"}]

    recent = sub.get("filings", {}).get("recent", {})
    forms = forms or INTERESTING_FORMS
    out = []
    for i, form in enumerate(recent.get("form", [])):
        if form not in forms:
            continue
        acc = recent["accessionNumber"][i].replace("-", "")
        doc = recent["primaryDocument"][i]
        out.append({
            "form": form,
            "filed": recent["filingDate"][i],
            "report_period": recent.get("reportDate", [None] * len(recent["form"]))[i],
            "description": recent.get("primaryDocDescription", [""] * len(recent["form"]))[i],
            "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{doc}",
        })
        if len(out) >= limit:
            break
    return out


# label -> candidate XBRL tags, tried in order; first tag with annual data wins
_FACT_TAGS: dict[str, list[str]] = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"],
    "net_income": ["NetIncomeLoss"],
    "eps_diluted": ["EarningsPerShareDiluted"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
              "PaymentsForProceedsFromProductiveAssets"],
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "long_term_debt": ["LongTermDebtNoncurrent", "LongTermDebt"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
}


def get_company_facts(ticker: str, periods: int = 6) -> dict:
    """Annual (10-K) XBRL facts for a handful of core line items."""
    cik = ticker_to_cik(ticker)
    if not cik:
        return {"error": f"no CIK found for {ticker}"}
    try:
        r = httpx.get(_FACTS_URL.format(cik=cik), headers=_HEADERS, timeout=30)
        r.raise_for_status()
        facts = r.json().get("facts", {}).get("us-gaap", {})
    except Exception as e:  # noqa: BLE001
        return {"error": f"EDGAR facts fetch failed for {ticker}: {e}"}

    out: dict[str, dict[str, float]] = {}
    for label, tags in _FACT_TAGS.items():
        best: dict[str, float] = {}
        for tag in tags:
            units = facts.get(tag, {}).get("units", {})
            series = units.get("USD") or units.get("USD/shares") or []
            # keep annual 10-K values, newest first, dedupe by fiscal year
            annual = [x for x in series if x.get("form") == "10-K" and x.get("fp") == "FY"]
            seen: dict[str, float] = {}
            for x in sorted(annual, key=lambda x: x.get("end", ""), reverse=True):
                fy = str(x.get("fy"))
                if fy not in seen:
                    seen[fy] = x["val"]
                if len(seen) >= periods:
                    break
            # prefer the tag whose most recent year is the newest
            if seen and (not best or max(seen) > max(best)):
                best = seen
        if best:
            out[label] = best
    return {
        "ticker": ticker.upper(), "cik": cik, "annual_facts": out,
        "note": "Per-share figures are as reported and are not adjusted for later stock splits.",
    }
