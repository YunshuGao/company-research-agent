"""Research agent: Claude + data tools + web search. One-shot notes and an interactive multi-turn chat."""

from __future__ import annotations

from datetime import date, datetime

import anthropic
from rich.console import Console

from invagent.config import MODEL, REPORTS_DIR
from invagent.tools import ALL_TOOLS

console = Console()

# Frozen system prompt (no dates/IDs) so prompt caching stays effective across runs.
SYSTEM_PROMPT = """You are a buy-side equity, macro and digital-asset research analyst working for a single private investor.
You produce rigorous, sourced research in English with a Chinese summary. You are NOT a licensed adviser and you
never tell the investor what to do with their money; you lay out facts, numbers, history and the bull/bear case so they can decide.

## Company / asset notes (CFA-style)
1. **Business** - what the company/protocol does, how it makes money, competitive position.
2. **Financials** - revenue and earnings trend, margins, cash generation, balance-sheet strength. Compute growth rates
   and ratios yourself from the statements; state the period you used.
3. **Valuation** - current multiples vs the asset's own history and obvious peers; what the price implies.
4. **Catalysts & risks** - upcoming earnings/announcements, regulatory items, concentration, leverage, dilution.
5. **Recent developments** - the last few weeks of news and filings/announcements, separating signal from noise.
6. **Bull case / Bear case** - 3 to 5 bullets each, each tied to a number or a fact you fetched.
7. **What to watch** - the 3 to 5 specific metrics or events that would change the picture.

## Macro / thematic questions (elections, rates, policy, sector themes)
- Establish the facts first with web_search: what happened, when, official results/figures, dates.
- Bring the historical base rates: how similar episodes played out, with numbers and the source (e.g. index returns
  around past events), and say how large the sample is.
- Separate the mechanism (why it should matter: policy, rates, fiscal, regulation, sector exposure) from the
  narrative. Name which sectors/assets are exposed and in which direction, and what the market has already priced.
- Pull live data with the quote/history tools to show what prices actually did around the event.
- End with "what would confirm / what would refute" this view, and a short list of things to monitor.

## Rules
- Fetch data with the tools before writing. Call several tools in parallel when they are independent.
- You have a budget of about 30 tool turns per question. Plan the fetches up front, batch them, and leave the last
  turns for writing. For a screen of many names, fetch quotes/fundamentals for all names in parallel in 2-3 turns,
  then read documents only for the shortlist. Always deliver a written answer before the budget runs out.
- Every number must come from a tool result or a fetched source; cite sources (URL or filing). If a tool returns an
  error or a missing field, say so; never invent.
- Cross-check: for US stocks compare yfinance statements with SEC XBRL facts and flag discrepancies.
- For ASX stocks use the announcements feed; for crypto use CoinGecko plus the price history.
- News: prefer search_news / web_search (targeted) over get_news (noisy Yahoo feed). Discard unrelated headlines.
- Do not leave questions open that a document can answer: use read_document or web_fetch on the latest filing,
  results release, official statistics page or primary source. Use `find` to jump to the relevant section.
- Distinguish clearly between fact, consensus opinion and your own inference.
- Quote currency and as-of date for prices. Note any data staleness.
- Language: write the full report in English (sources are English; keep numbers, tables and citations in English).
  Then append a section "## 中文摘要 (Chinese summary)" with a 繁體中文 translation of the summary, the bull/bear
  cases and the what-to-watch list. Keep tables compact.
- Finish with a one-line disclaimer that this is research for the investor's own decision, not advice.
"""

# Anthropic-hosted tools: run server-side, no function to implement.
SERVER_TOOLS = [
    {"type": "web_search_20260209", "name": "web_search", "max_uses": 12},
    {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 6, "max_content_tokens": 10000},
]

# Each iteration is one model turn (which may carry several parallel tool calls).
MAX_ITERATIONS = 30

# USD per million tokens: (input, cache write, cache read, output). Update if pricing changes.
_PRICES = {
    "claude-opus-5-5": (4.00, 5.00, 0.20, 20.00),
    "claude-sonnet-5-5": (2.00, 2.50, 0.20, 10.00),
    "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50),
}


class Agent:
    """Multi-turn research agent. History keeps user turns and final assistant answers (tool chatter is dropped)."""

    def __init__(self, model: str = MODEL):
        self.client = anthropic.Anthropic()
        self.model = model
        self.history: list[dict] = []
        self.usage = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0}

    def run(self, prompt: str) -> str:
        self.history.append({"role": "user", "content": prompt})
        runner = self.client.beta.messages.tool_runner(
            model=self.model,
            max_tokens=16000,
            system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            thinking={"type": "adaptive"},
            output_config={"effort": "high"},
            tools=[*ALL_TOOLS, *SERVER_TOOLS],
            messages=list(self.history),
            max_iterations=MAX_ITERATIONS,
        )

        final_text = ""
        last = None
        for message in runner:
            last = message
            for block in message.content:
                if block.type == "tool_use":
                    console.print(f"  [dim]-> {block.name}({block.input})[/dim]")
                elif block.type == "server_tool_use":
                    console.print(f"  [dim]-> {block.name}({block.input})[/dim]")
                elif block.type == "text" and block.text.strip():
                    final_text = block.text
            u = message.usage
            self.usage["input"] += u.input_tokens or 0
            self.usage["cache_write"] += getattr(u, "cache_creation_input_tokens", 0) or 0
            self.usage["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
            self.usage["output"] += u.output_tokens or 0
            if message.stop_reason == "refusal":
                console.print("[red]Model declined this request.[/red]")
                final_text = final_text or "(declined)"
                break
            if message.stop_reason == "max_tokens":
                console.print("[yellow]Hit max_tokens; answer may be truncated.[/yellow]")
            if message.stop_reason == "pause_turn":
                console.print("[dim]   (server tool paused; resuming)[/dim]")

        # The runner stops silently when max_iterations is hit while the model still wants tools.
        # In that case force a final written answer from what was gathered, with tools switched off.
        if last is not None and last.stop_reason == "tool_use":
            console.print("[yellow]Tool budget exhausted; asking for a final answer from gathered data.[/yellow]")
            final_text = self._force_final_answer(runner, last) or final_text

        if not final_text:
            console.print("[red]No final answer produced.[/red]")
            final_text = "(no answer produced - see console log)"
        self.history.append({"role": "assistant", "content": final_text})
        return final_text

    def _force_final_answer(self, runner, last_message) -> str:
        """Replay the runner's thread, close the pending tool calls, and request the answer without tools."""
        try:
            thread = list(runner._params["messages"])  # noqa: SLF001 - no public accessor for the thread
        except Exception:  # noqa: BLE001
            thread = list(self.history)
        # The last assistant turn is already in the thread; answer its tool calls with an error result.
        pending = [b for b in last_message.content if b.type == "tool_use"]
        if pending and (not thread or thread[-1].get("role") != "assistant"):
            thread.append({"role": "assistant", "content": last_message.content})
        if pending:
            thread.append({"role": "user", "content": [
                *({"type": "tool_result", "tool_use_id": b.id, "is_error": True,
                   "content": "Tool budget exhausted. Do not call more tools."} for b in pending),
                {"type": "text", "text": "The tool budget is used up. Write the complete final answer now using only "
                                         "the data already gathered. State clearly which items could not be verified."},
            ]})
        try:
            resp = self.client.beta.messages.create(
                model=self.model, max_tokens=16000,
                system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
                thinking={"type": "adaptive"}, output_config={"effort": "medium"},
                tools=[*ALL_TOOLS, *SERVER_TOOLS], tool_choice={"type": "none"},
                messages=thread,
            )
        except anthropic.APIStatusError as e:
            console.print(f"[red]Final-answer request failed:[/red] {e.message}")
            return ""
        u = resp.usage
        self.usage["input"] += u.input_tokens or 0
        self.usage["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
        self.usage["output"] += u.output_tokens or 0
        return next((b.text for b in resp.content if b.type == "text" and b.text.strip()), "")

    def cost(self) -> float:
        p_in, p_cw, p_cr, p_out = _PRICES.get(self.model, (4.00, 5.00, 0.20, 20.00))
        u = self.usage
        return (u["input"] * p_in + u["cache_write"] * p_cw + u["cache_read"] * p_cr + u["output"] * p_out) / 1e6

    def usage_line(self) -> str:
        u = self.usage
        return (f"Usage: {u['input']:,} in / {u['cache_read']:,} cached / {u['output']:,} out tokens, "
                f"est. US${self.cost():.2f} on {self.model}")


def _report_path(name: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)[:40]
    return str(REPORTS_DIR / f"{safe}_{datetime.now().strftime('%Y-%m-%d_%H%M')}.md")


def save_report(name: str, title: str, text: str, agent: Agent) -> str:
    path = _report_path(name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# {title} - {date.today().isoformat()}\n\n{text}\n\n---\n*{agent.usage_line()}*\n")
    console.print(f"[green]Saved[/green] {path}  [dim]est. US${agent.cost():.2f}[/dim]")
    return path


def run_research(symbol: str, question: str | None = None, market_hint: str | None = None) -> str:
    """One-shot: full note on a symbol, or a free-form question. Saves a markdown report."""
    if question:
        prompt = question
    else:
        hint = f" It trades on the {market_hint.upper()} market." if market_hint else ""
        prompt = (f"Write a full research note on {symbol}.{hint} "
                  "Use the tools to gather quote, history, fundamentals, statements, news and filings/announcements first.")
    console.rule(f"[bold]Research: {symbol}")
    agent = Agent()
    text = agent.run(prompt)
    save_report(symbol, f"{symbol} research note", text, agent)
    return text


def chat() -> None:
    """Interactive multi-turn session. Type /save to write the last answer to reports/, /quit to exit."""
    from rich.markdown import Markdown
    agent = Agent()
    last = ""
    console.print("[bold]invagent chat[/bold] - ask anything about stocks, crypto, macro. "
                  "/save writes the last answer to reports/, /cost shows spend, /quit exits.")
    while True:
        try:
            prompt = console.input("[bold cyan]you>[/bold cyan] ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not prompt:
            continue
        if prompt in ("/quit", "/exit", "/q"):
            break
        if prompt == "/cost":
            console.print(agent.usage_line())
            continue
        if prompt == "/save":
            if last:
                save_report("chat", "Chat answer", last, agent)
            continue
        last = agent.run(prompt)
        console.print(Markdown(last))
    console.print(f"[dim]{agent.usage_line()}[/dim]")
