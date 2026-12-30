"""Alert delivery: always the console, and WhatsApp or Telegram when they are configured in .env."""

from __future__ import annotations

import time

import httpx
from rich.console import Console

from invagent.config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, WHATSAPP_APIKEY, WHATSAPP_PHONE

console = Console()

_LIMIT = 3800  # Telegram refuses messages over 4096 characters
_WHATSAPP_LIMIT = 1200  # CallMeBot takes the text in the web address, so each message has to stay short


def _telegram(text: str) -> None:
    httpx.post(
        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
        json={"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode": "Markdown"},
        timeout=15,
    ).raise_for_status()


def _whatsapp(text: str) -> None:
    r = httpx.get(
        "https://api.callmebot.com/whatsapp.php",
        params={"phone": "".join(WHATSAPP_PHONE.split()), "apikey": WHATSAPP_APIKEY.strip(), "text": text},
        timeout=30,
    )
    r.raise_for_status()
    # CallMeBot answers "200 OK" even when it fails, so the reply itself has to be read.
    if "Message queued" not in r.text and "sent" not in r.text.lower():
        raise RuntimeError("CallMeBot did not confirm the message")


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


def _deliver(name: str, post, text: str, limit: int) -> None:
    parts = split_message(text, limit)
    try:
        for i, part in enumerate(parts):
            if i:
                time.sleep(3)  # keeps the parts in order
            post(part)
        console.print(f"[dim]sent via {name} ({len(parts)} message{'s' if len(parts) > 1 else ''})[/dim]")
    except Exception as e:  # noqa: BLE001 - a failed alert must not stop the run; never print the URL, it holds the key
        console.print(f"[red]{name} send failed:[/red] {type(e).__name__}")


def send(text: str) -> None:
    console.print(text)
    if WHATSAPP_PHONE and WHATSAPP_APIKEY:
        _deliver("WhatsApp", _whatsapp, text, _WHATSAPP_LIMIT)
    if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        _deliver("Telegram", _telegram, text, _LIMIT)
