"""Watchlist monitor: rule-based checks, de-duplicated against saved state, optional LLM summary."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timezone

from rich.console import Console
from rich.table import Table

from invagent import notify
from invagent.config import STATE_FILE, WatchItem, Watchlist, load_watchlist
from invagent.data import asx, crypto, edgar, prices

console = Console()


@dataclass
class Alert:
    symbol: str
    kind: str      # move | 52w_high | 52w_low | announcement | filing | earnings
    key: str       # unique id used for de-duplication
    text: str


def _load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"seen": {}, "last_run": None}


def _save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def _fmt_pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:+.2f}%"


def _check_equity(item: WatchItem, th, today: str) -> tuple[dict, list[Alert]]:
    q = prices.get_quote(item.symbol)
    alerts: list[Alert] = []
    # No price yet (e.g. an IPO before its first trade) still gets the filings check below,
    # which is exactly when the final prospectus (424B4) matters most.
    has_price = "error" not in q
    chg = (q.get("change_1d_pct") or 0.0) if has_price else 0.0
    if abs(chg) >= th.daily_move_pct:
        alerts.append(Alert(item.symbol, "move", f"move:{item.symbol}:{q['as_of'][:10]}",
                            f"{item.symbol} moved {_fmt_pct(chg)} today to {q['price']} {q.get('currency', '')}"))

    if q.get("pct_from_52w_high") is not None and q["pct_from_52w_high"] >= -th.near_52w_pct:
        alerts.append(Alert(item.symbol, "52w_high", f"52h:{item.symbol}:{today}",
                            f"{item.symbol} is within {th.near_52w_pct}% of its 52-week high ({q['high_52w']})"))
    if q.get("pct_from_52w_low") is not None and q["pct_from_52w_low"] <= th.near_52w_pct:
        alerts.append(Alert(item.symbol, "52w_low", f"52l:{item.symbol}:{today}",
                            f"{item.symbol} is within {th.near_52w_pct}% of its 52-week low ({q['low_52w']})"))

    # Earnings proximity
    ed = prices.get_earnings_dates(item.symbol).get("earnings_dates") or []
    for d in ed:
        try:
            dt = datetime.fromisoformat(str(d)[:19]).date()
        except ValueError:
            continue
        delta = (dt - date.today()).days
        if 0 <= delta <= th.earnings_within_days:
            alerts.append(Alert(item.symbol, "earnings", f"earn:{item.symbol}:{dt.isoformat()}",
                                f"{item.symbol} reports earnings in {delta} day(s) on {dt.isoformat()}"))
            break

    # Market-specific feeds: only items from the last RECENT_DAYS so the first run doesn't flood
    if item.market == "asx" and item.asx_code:
        for a in asx.get_announcements(item.asx_code, count=10, market_sensitive_only=True):
            if a.get("id") and _is_recent(a.get("date")):
                alerts.append(Alert(item.symbol, "announcement", f"asx:{item.asx_code}:{a['id']}",
                                    f"ASX {item.asx_code} price-sensitive: {a['headline']} ({str(a['date'])[:10]}) {a['pdf_url']}"))
    elif item.market == "us":
        # S-1/A and 424B4 matter for new listings: the 424B4 is the final IPO prospectus with the price.
        for f in edgar.get_filings(item.symbol, limit=8,
                                   forms={"10-K", "10-Q", "8-K", "SC 13D", "SC 13G", "S-1/A", "424B4"}):
            if f.get("url") and _is_recent(f.get("filed")):
                alerts.append(Alert(item.symbol, "filing", f"sec:{item.symbol}:{f['url']}",
                                    f"SEC {item.symbol} {f['form']} filed {f['filed']}: {f['description'] or ''} {f['url']}"))
    return q, alerts


RECENT_DAYS = 7


def _is_recent(d: str | None) -> bool:
    if not d:
        return False
    try:
        dt = datetime.fromisoformat(str(d).replace("Z", "+00:00")[:25]).date()
    except ValueError:
        return False
    return (date.today() - dt).days <= RECENT_DAYS


def _check_crypto(items: list[WatchItem], th) -> tuple[dict[str, dict], list[Alert]]:
    ids = [i.coingecko_id for i in items if i.coingecko_id]
    rows = crypto.get_markets(ids) if ids else []
    by_id = {r.get("id"): r for r in rows if "id" in r}
    alerts: list[Alert] = []
    today = date.today().isoformat()
    for it in items:
        r = by_id.get(it.coingecko_id)
        if not r:
            continue
        chg = r.get("change_24h_pct") or 0.0
        if abs(chg) >= th.crypto_move_pct:
            alerts.append(Alert(it.symbol, "move", f"move:{it.symbol}:{today}",
                                f"{r['symbol']} moved {_fmt_pct(chg)} in 24h to ${r['price']:,}"))
        if r.get("ath_change_pct") is not None and r["ath_change_pct"] >= -th.near_52w_pct:
            alerts.append(Alert(it.symbol, "52w_high", f"ath:{it.symbol}:{today}",
                                f"{r['symbol']} is within {th.near_52w_pct}% of its all-time high (${r['ath']:,})"))
    return by_id, alerts


def _p1(x: float | None) -> str:
    return "  n/a" if x is None else f"{x:+.1f}%"


def _build_brief(today: str, new_alerts: list[Alert], rows: list[dict]) -> str:
    """Daily phone brief: holdings, new alerts, biggest movers, and the full watchlist in a monospace block."""
    out = [f"*Daily brief {today}*", ""]

    holds = [r for r in rows if r["holding"]]
    if holds:
        out.append("*Holdings*")
        for r in holds:
            if r.get("error"):
                out.append(f"• {r['symbol']}: no price yet")
            else:
                out.append(f"• {r['symbol']} {r['price']}  1 day {_p1(r['d1'])}  1 month {_p1(r['m1'])}")
        out.append("")

    if new_alerts:
        out.append(f"*New alerts ({len(new_alerts)})*")
        out += [f"• {a.text}" for a in new_alerts]
    else:
        out.append("*New alerts*: none")
    out.append("")

    priced = [r for r in rows if not r.get("error") and r.get("d1") is not None]
    if priced:
        up = sorted((r for r in priced if r["d1"] > 0), key=lambda r: r["d1"], reverse=True)[:3]
        down = sorted((r for r in priced if r["d1"] < 0), key=lambda r: r["d1"])[:3]
        out.append("*Up most*: " + ("  ".join(f"{r['symbol']} {_p1(r['d1'])}" for r in up) or "none"))
        out.append("*Down most*: " + ("  ".join(f"{r['symbol']} {_p1(r['d1'])}" for r in down) or "none"))
        out.append("")

    out.append("*Watchlist*")
    out.append("```")
    out.append(f"{'':<7}{'Price':>10}{'1d':>7}{'1m':>7}")
    for r in rows:
        if r["holding"]:  # already shown at the top
            continue
        sym = r["symbol"][:7]
        if r.get("error"):
            out.append(f"{sym:<7}{'—':>10}")
        else:
            out.append(f"{sym:<7}{r['price']:>10}{_p1(r['d1']):>7}{_p1(r['m1']):>7}")
    out.append("```")
    out.append("_Prices are delayed. For research only, not financial advice_")
    return "\n".join(out)


def run_monitor(watchlist: Watchlist | None = None, summarize: bool = False, send: bool = True) -> list[Alert]:
    wl = watchlist or load_watchlist()
    th = wl.thresholds
    state = _load_state()
    seen: dict[str, str] = state.setdefault("seen", {})
    today = date.today().isoformat()

    table = Table(title=f"Watchlist {today}")
    for col in ("Symbol", "Price", "1d", "1w", "1m", "vs 52w high", "Note"):
        table.add_column(col)

    all_alerts: list[Alert] = []
    rows: list[dict] = []  # compact snapshot for the phone brief

    equities = [i for i in wl.items if i.market in ("asx", "us")]
    cryptos = [i for i in wl.items if i.market == "crypto"]

    for item in equities:
        try:
            q, alerts = _check_equity(item, th, today)
        except Exception as e:  # noqa: BLE001 - one bad symbol must not stop the whole run
            q, alerts = {"error": f"{type(e).__name__}: {str(e)[:80]}"}, []
        all_alerts.extend(alerts)
        holding = item.note.upper().startswith("HOLDING")
        if "error" in q:
            table.add_row(item.symbol, "error", "", "", "", "", q["error"])
            rows.append({"symbol": item.symbol, "error": q["error"], "holding": holding})
        else:
            table.add_row(item.symbol, f"{q['price']} {q.get('currency') or ''}", _fmt_pct(q.get("change_1d_pct")),
                          _fmt_pct(q.get("change_1w_pct")), _fmt_pct(q.get("change_1m_pct")),
                          _fmt_pct(q.get("pct_from_52w_high")), item.note.split("|")[0].strip()[:28])
            rows.append({"symbol": item.symbol, "price": f"{q['price']:,.2f}", "d1": q.get("change_1d_pct"),
                         "m1": q.get("change_1m_pct"), "holding": holding})

    by_id, c_alerts = _check_crypto(cryptos, th)
    all_alerts.extend(c_alerts)
    for it in cryptos:
        r = by_id.get(it.coingecko_id)
        if r:
            table.add_row(it.symbol, f"${r['price']:,}", _fmt_pct(r.get("change_24h_pct")),
                          _fmt_pct(r.get("change_7d_pct")), _fmt_pct(r.get("change_30d_pct")),
                          _fmt_pct(r.get("ath_change_pct")), it.note)
            rows.append({"symbol": it.symbol.replace("-USD", ""), "price": f"${r['price']:,.0f}",
                         "d1": r.get("change_24h_pct"), "m1": r.get("change_30d_pct"), "holding": False})

    console.print(table)

    new_alerts = [a for a in all_alerts if a.key not in seen]
    for a in new_alerts:
        seen[a.key] = today
    state["last_run"] = datetime.now(timezone.utc).isoformat()
    _save_state(state)

    if not new_alerts:
        console.print("[dim]No new alerts.[/dim]")
    if send:
        notify.send(_build_brief(today, new_alerts, rows))

    if summarize and new_alerts:
        from invagent.research import run_research
        bullet = "\n".join(f"- {a.text}" for a in new_alerts)
        run_research("watchlist-briefing", question=(
            "Here are today's new watchlist alerts. For each, fetch whatever context you need and write a short "
            "briefing (2-4 sentences per alert) on what happened and whether it changes the thesis.\n\n" + bullet))

    return new_alerts
