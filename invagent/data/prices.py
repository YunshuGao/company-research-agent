"""Prices, fundamentals, statements and news via yfinance.

Works for ASX (CBA.AX), US (NVDA) and crypto (BTC-USD) symbols alike.
"""

from __future__ import annotations

import math
import time
from datetime import datetime, timezone
from typing import Any

import pandas as pd
import yfinance as yf


def _clean(v: Any) -> Any:
    """Make numpy/pandas scalars JSON-safe and drop NaN."""
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if hasattr(v, "item"):
        try:
            return _clean(v.item())
        except Exception:
            return str(v)
    if isinstance(v, (pd.Timestamp, datetime)):
        return v.isoformat()
    return v


def get_quote(symbol: str) -> dict:
    """Latest price, day change, 52-week range, market cap, basic valuation."""
    try:
        t = yf.Ticker(symbol)
        hist = t.history(period="1y", auto_adjust=True)
        if hist.empty:  # Yahoo sometimes returns an empty frame under load: retry once
            time.sleep(2)
            hist = t.history(period="1y", auto_adjust=True)
        if hist.empty:
            return {"symbol": symbol, "error": "no price data (not trading yet, delisted, or wrong symbol)"}
        try:
            info = t.info or {}
        except Exception:  # noqa: BLE001 - info is optional; prices are what matter
            info = {}
    except Exception as e:  # noqa: BLE001 - network/DNS errors must not crash the daily monitor
        return {"symbol": symbol, "error": f"price fetch failed: {type(e).__name__}: {str(e)[:120]}"}

    last = float(hist["Close"].iloc[-1])
    prev = float(hist["Close"].iloc[-2]) if len(hist) > 1 else last
    high_52 = float(hist["High"].max())
    low_52 = float(hist["Low"].min())

    def pct(a: float, b: float) -> float | None:
        return round((a / b - 1) * 100, 2) if b else None

    return {
        "symbol": symbol,
        "name": info.get("longName") or info.get("shortName"),
        "currency": info.get("currency"),
        "price": round(last, 4),
        "prev_close": round(prev, 4),
        "change_1d_pct": pct(last, prev),
        "change_1w_pct": pct(last, float(hist["Close"].iloc[-6])) if len(hist) > 6 else None,
        "change_1m_pct": pct(last, float(hist["Close"].iloc[-22])) if len(hist) > 22 else None,
        "change_1y_pct": pct(last, float(hist["Close"].iloc[0])),
        "high_52w": round(high_52, 4),
        "low_52w": round(low_52, 4),
        "pct_from_52w_high": pct(last, high_52),
        "pct_from_52w_low": pct(last, low_52),
        "market_cap": _clean(info.get("marketCap")),
        "pe_trailing": _clean(info.get("trailingPE")),
        "pe_forward": _clean(info.get("forwardPE")),
        "dividend_yield": _clean(info.get("dividendYield")),
        "beta": _clean(info.get("beta")),
        "as_of": hist.index[-1].isoformat(),
    }


def get_history_summary(symbol: str, period: str = "1y") -> dict:
    """Compressed price history: monthly closes + simple volatility and drawdown stats."""
    hist = yf.Ticker(symbol).history(period=period, auto_adjust=True)
    if hist.empty:
        return {"symbol": symbol, "error": "no price data"}
    close = hist["Close"]
    monthly = close.resample("ME").last()
    daily_ret = close.pct_change().dropna()
    running_max = close.cummax()
    drawdown = (close / running_max - 1).min()
    return {
        "symbol": symbol,
        "period": period,
        "monthly_closes": {d.strftime("%Y-%m"): round(float(v), 4) for d, v in monthly.items()},
        "annualised_volatility_pct": round(float(daily_ret.std() * math.sqrt(252) * 100), 2),
        "max_drawdown_pct": round(float(drawdown * 100), 2),
        "avg_daily_volume": _clean(hist["Volume"].mean()),
        "sma_50": round(float(close.tail(50).mean()), 4),
        "sma_200": round(float(close.tail(200).mean()), 4) if len(close) >= 200 else None,
    }


_FUNDAMENTAL_KEYS = [
    "sector", "industry", "country", "fullTimeEmployees",
    "marketCap", "enterpriseValue",
    "trailingPE", "forwardPE", "priceToBook", "enterpriseToEbitda", "priceToSalesTrailing12Months",
    "profitMargins", "operatingMargins", "grossMargins", "returnOnEquity", "returnOnAssets",
    "revenueGrowth", "earningsGrowth",
    "totalRevenue", "ebitda", "netIncomeToCommon", "freeCashflow", "operatingCashflow",
    "totalCash", "totalDebt", "debtToEquity", "currentRatio", "quickRatio",
    "dividendYield", "payoutRatio", "fiveYearAvgDividendYield",
    "sharesOutstanding", "floatShares", "heldPercentInsiders", "heldPercentInstitutions",
    "targetMeanPrice", "recommendationKey", "numberOfAnalystOpinions",
]


def get_fundamentals(symbol: str) -> dict:
    """Key ratios and business description (equities only; crypto returns little)."""
    info = yf.Ticker(symbol).info or {}
    out = {"symbol": symbol, "name": info.get("longName")}
    for k in _FUNDAMENTAL_KEYS:
        if k in info:
            out[k] = _clean(info[k])
    desc = info.get("longBusinessSummary")
    if desc:
        out["business_summary"] = desc[:1500]
    return out


def _frame_to_dict(df: pd.DataFrame, max_cols: int = 4, rows: list[str] | None = None) -> dict:
    if df is None or df.empty:
        return {}
    df = df.iloc[:, :max_cols]
    if rows:
        df = df.loc[[r for r in rows if r in df.index]]
    out: dict[str, dict] = {}
    for col in df.columns:
        key = col.strftime("%Y-%m-%d") if hasattr(col, "strftime") else str(col)
        out[key] = {str(idx): _clean(val) for idx, val in df[col].items() if _clean(val) is not None}
    return out


_IS_ROWS = ["Total Revenue", "Gross Profit", "Operating Income", "EBITDA", "Net Income",
            "Diluted EPS", "Interest Expense", "Tax Provision"]
_BS_ROWS = ["Total Assets", "Total Liabilities Net Minority Interest", "Stockholders Equity",
            "Cash And Cash Equivalents", "Total Debt", "Net Debt", "Current Assets",
            "Current Liabilities", "Goodwill And Other Intangible Assets", "Ordinary Shares Number"]
_CF_ROWS = ["Operating Cash Flow", "Capital Expenditure", "Free Cash Flow",
            "Repurchase Of Capital Stock", "Cash Dividends Paid", "Issuance Of Debt",
            "Repayment Of Debt", "Stock Based Compensation"]


def get_financial_statements(symbol: str, quarterly: bool = False) -> dict:
    """Condensed income statement, balance sheet and cash flow (last 4 periods)."""
    t = yf.Ticker(symbol)
    if quarterly:
        inc, bs, cf = t.quarterly_financials, t.quarterly_balance_sheet, t.quarterly_cashflow
    else:
        inc, bs, cf = t.financials, t.balance_sheet, t.cashflow
    return {
        "symbol": symbol,
        "frequency": "quarterly" if quarterly else "annual",
        "income_statement": _frame_to_dict(inc, rows=_IS_ROWS),
        "balance_sheet": _frame_to_dict(bs, rows=_BS_ROWS),
        "cash_flow": _frame_to_dict(cf, rows=_CF_ROWS),
    }


def get_news(symbol: str, limit: int = 10) -> list[dict]:
    """Recent headlines from Yahoo Finance."""
    items = yf.Ticker(symbol).news or []
    out = []
    for n in items[:limit]:
        c = n.get("content") or n  # yfinance >=0.2.5x nests under "content"
        ts = c.get("pubDate") or c.get("providerPublishTime")
        if isinstance(ts, (int, float)):
            ts = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
        out.append({
            "title": c.get("title"),
            "publisher": (c.get("provider") or {}).get("displayName") if isinstance(c.get("provider"), dict) else c.get("publisher"),
            "published": ts,
            "url": (c.get("canonicalUrl") or {}).get("url") if isinstance(c.get("canonicalUrl"), dict) else c.get("link"),
            "summary": (c.get("summary") or "")[:300],
        })
    return out


def get_earnings_dates(symbol: str) -> dict:
    """Next earnings date(s) if known."""
    t = yf.Ticker(symbol)
    try:
        cal = t.calendar or {}
    except Exception:
        cal = {}
    dates = cal.get("Earnings Date") if isinstance(cal, dict) else None
    if dates is None:
        return {"symbol": symbol, "earnings_dates": []}
    if not isinstance(dates, (list, tuple)):
        dates = [dates]
    return {"symbol": symbol, "earnings_dates": [str(d) for d in dates]}
