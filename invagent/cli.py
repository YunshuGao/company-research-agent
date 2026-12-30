"""Command-line entry point.

    invagent research MSFT
    invagent research CBA.AX --market asx
    invagent ask "What does the latest 10-Q of MSFT say about customer concentration?"
    invagent chat
    invagent monitor [--summarize] [--no-send]
    invagent quote BTC-USD
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from rich.console import Console
from rich.markdown import Markdown

import invagent.config  # noqa: F401 - loads .env on import so the key check below sees it

console = Console()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="invagent", description="Company research agent and watchlist check")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("research", help="Full research note on one company")
    r.add_argument("symbol")
    r.add_argument("--market", choices=["asx", "us", "crypto"], help="Hint for the agent")

    a = sub.add_parser("ask", help="Free-form question; the agent decides which tools to call")
    a.add_argument("question")

    sub.add_parser("chat", help="Interactive session with the research agent")

    m = sub.add_parser("monitor", help="Check the watchlist and show new alerts (no API key needed)")
    m.add_argument("--summarize", action="store_true", help="Ask the agent to explain each new alert")
    m.add_argument("--no-send", action="store_true", help="Show the table only, without the brief")

    q = sub.add_parser("quote", help="Raw quote as JSON (no API key needed)")
    q.add_argument("symbol")

    args = p.parse_args(argv)

    if args.cmd == "quote":
        from invagent.data import prices
        console.print_json(json.dumps(prices.get_quote(args.symbol), default=str))
        return 0

    needs_key = args.cmd != "monitor" or args.summarize
    if needs_key and not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        console.print("[red]ANTHROPIC_API_KEY is not set.[/red] Copy .env.example to .env and fill it in. "
                      "`monitor` and `quote` work without it.")
        return 2

    if args.cmd == "monitor":
        from invagent.monitor import run_monitor
        run_monitor(summarize=args.summarize, send=not args.no_send)
        return 0

    from invagent.research import chat, run_research
    if args.cmd == "chat":
        chat()
        return 0
    if args.cmd == "research":
        text = run_research(args.symbol, market_hint=args.market)
    else:
        text = run_research("question", question=args.question)
    console.print(Markdown(text))
    return 0


if __name__ == "__main__":
    sys.exit(main())
