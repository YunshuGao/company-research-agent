"""Tool definitions exposed to the research agent (Anthropic tool runner, @beta_tool)."""

from __future__ import annotations

import json

from anthropic import beta_tool

from invagent.data import asx, crypto, edgar, fetch, news, prices


def _j(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


@beta_tool
def get_quote(symbol: str) -> str:
    """Latest price, 1d/1w/1m/1y change, 52-week range, market cap and headline valuation.

    Args:
        symbol: yfinance symbol. ASX stocks need the .AX suffix (CBA.AX), US stocks are bare (NVDA),
            crypto uses PAIR-USD (BTC-USD).
    """
    return _j(prices.get_quote(symbol))


@beta_tool
def get_price_history(symbol: str, period: str = "1y") -> str:
    """Monthly closes, annualised volatility, max drawdown, 50/200-day moving averages.

    Args:
        symbol: yfinance symbol (see get_quote).
        period: yfinance period string: 6mo, 1y, 2y, 5y.
    """
    return _j(prices.get_history_summary(symbol, period))


@beta_tool
def get_fundamentals(symbol: str) -> str:
    """Business description plus valuation, profitability, growth, leverage and ownership ratios.

    Equities only; returns little for crypto symbols.

    Args:
        symbol: yfinance symbol (see get_quote).
    """
    return _j(prices.get_fundamentals(symbol))


@beta_tool
def get_financial_statements(symbol: str, quarterly: bool = False) -> str:
    """Condensed income statement, balance sheet and cash flow for the last 4 periods.

    Args:
        symbol: yfinance symbol (see get_quote).
        quarterly: True for the last 4 quarters, False (default) for the last 4 fiscal years.
    """
    return _j(prices.get_financial_statements(symbol, quarterly))


@beta_tool
def get_news(symbol: str, limit: int = 10) -> str:
    """Recent news headlines with publisher, date, URL and a short summary.

    Args:
        symbol: yfinance symbol (see get_quote).
        limit: Maximum number of headlines (default 10).
    """
    return _j(prices.get_news(symbol, limit))


@beta_tool
def get_earnings_dates(symbol: str) -> str:
    """Next scheduled earnings/results date(s) if known.

    Args:
        symbol: yfinance symbol (see get_quote).
    """
    return _j(prices.get_earnings_dates(symbol))


@beta_tool
def get_asx_announcements(asx_code: str, count: int = 20, market_sensitive_only: bool = False) -> str:
    """Recent ASX company announcements (headline, date, market-sensitive flag, PDF URL).

    Args:
        asx_code: Three-letter ASX code without suffix, e.g. CBA, BHP, WBC.
        count: Number of announcements to return (default 20).
        market_sensitive_only: True to return only price-sensitive announcements.
    """
    return _j(asx.get_announcements(asx_code, count, market_sensitive_only))


@beta_tool
def get_sec_filings(ticker: str, limit: int = 15) -> str:
    """Recent SEC EDGAR filings (10-K, 10-Q, 8-K, insider Form 4, 13D/G ...) with URLs.

    Args:
        ticker: US ticker, e.g. NVDA, META.
        limit: Maximum number of filings (default 15).
    """
    return _j(edgar.get_filings(ticker, limit))


@beta_tool
def get_sec_company_facts(ticker: str, periods: int = 6) -> str:
    """Audited annual (10-K) XBRL figures: revenue, net income, diluted EPS, operating cash flow,
    capex, equity, long-term debt, cash. Use this to cross-check yfinance statements.

    Args:
        ticker: US ticker, e.g. NVDA.
        periods: Number of fiscal years to return (default 6).
    """
    return _j(edgar.get_company_facts(ticker, periods))


@beta_tool
def get_crypto_markets(coingecko_ids: str) -> str:
    """Price, market cap, volume, 24h/7d/30d/1y change, ATH distance and supply for one or more coins.

    Args:
        coingecko_ids: Comma-separated CoinGecko ids, e.g. "bitcoin,ethereum,solana".
    """
    ids = [x.strip() for x in coingecko_ids.split(",") if x.strip()]
    return _j(crypto.get_markets(ids))


@beta_tool
def get_crypto_overview(coingecko_id: str) -> str:
    """Project description, categories, supply schedule, developer activity and sentiment for one coin.

    Args:
        coingecko_id: CoinGecko id, e.g. bitcoin, ethereum, solana.
    """
    return _j(crypto.get_coin_overview(coingecko_id))


@beta_tool
def search_news(query: str, limit: int = 15, days: int = 30) -> str:
    """Search recent news headlines for a company, coin or topic (Google News). Much more targeted
    than get_news. Use the company name plus ticker, e.g. "NVIDIA NVDA" or "Commonwealth Bank CBA".

    Args:
        query: Search terms; wrap exact phrases in double quotes.
        limit: Maximum headlines (default 15).
        days: Look-back window in days (default 30).
    """
    return _j(news.search_news(query, limit, days))


@beta_tool
def read_document(url: str, find: str = "") -> str:
    """Read the text of a SEC filing, ASX announcement PDF, or news article URL returned by another tool.
    Use it to check what an 8-K actually says, read the segment table in a 10-Q, or read a results release.
    Long documents are truncated; pass `find` to get text windows around a keyword instead
    (e.g. find="segment", find="debt", find="guidance").

    Args:
        url: The document URL (from get_sec_filings, get_asx_announcements, search_news, get_news).
        find: Optional keyword; when given, returns up to 4 excerpts, one around each match.
    """
    return _j(fetch.read_document(url, find=find or None))


ALL_TOOLS = [
    get_quote,
    search_news,
    read_document,
    get_price_history,
    get_fundamentals,
    get_financial_statements,
    get_news,
    get_earnings_dates,
    get_asx_announcements,
    get_sec_filings,
    get_sec_company_facts,
    get_crypto_markets,
    get_crypto_overview,
]
