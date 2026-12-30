"""Alert delivery: always the console, and Telegram when it is configured in .env."""

from __future__ import annotations

import httpx
from rich.console import Console

from invagent.config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID

console = Console()

_LIMIT = 3800  # Telegram refuses messages over 4096 characters


def _telegram(text: str) -> None:
    httpx.post(
        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
        json={"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode": "Markdown"},
        timeout=15,
    ).raise_for_status()


def split_message(text: str, limit: int = _LIMIT) -> list[str]:
    """Split on line boundaries, keeping ``` blocks balanced across the parts."""
    parts, cur, in_code = [], [], False
    for line in text.split("\n"):
        projected = len("\n".join(cur + [line])) + (4 if in_code else 0)
        if cur and projected > limit:
            if in_code:
                cur.append("```")
            parts.append("\n".join(cur))
            cur = ["```"] if in_code else []
        cur.append(line)
        if line.strip() == "```":
            in_code = not in_code
    if cur:
        parts.append("\n".join(cur))
    return parts


def send(text: str) -> None:
    console.print(text)
    if not (TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID):
        return
    try:
        for part in split_message(text):
            _telegram(part)
    except Exception as e:  # noqa: BLE001 - a failed alert must not stop the run; never print the URL, it holds the token
        console.print(f"[red]Telegram send failed:[/red] {type(e).__name__}")
