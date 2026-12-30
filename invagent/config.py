"""Paths, environment, and watchlist loading."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
REPORTS_DIR = ROOT / "reports"
WATCHLIST_FILE = CONFIG_DIR / "watchlist.yaml"
STATE_FILE = DATA_DIR / "monitor_state.json"

DATA_DIR.mkdir(exist_ok=True)
REPORTS_DIR.mkdir(exist_ok=True)


def _load_dotenv() -> None:
    """Minimal .env loader so we don't need python-dotenv."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()

EDGAR_USER_AGENT = os.environ.get("EDGAR_USER_AGENT", "invagent/0.1 (contact@example.com)")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
WHATSAPP_PHONE = os.environ.get("WHATSAPP_PHONE", "")
WHATSAPP_APIKEY = os.environ.get("WHATSAPP_APIKEY", "")

MODEL = os.environ.get("INVAGENT_MODEL", "claude-opus-5-5")


@dataclass
class WatchItem:
    symbol: str
    market: str  # asx | us | crypto
    note: str = ""
    asx_code: str | None = None
    coingecko_id: str | None = None


@dataclass
class Thresholds:
    daily_move_pct: float = 4.0
    crypto_move_pct: float = 7.0
    near_52w_pct: float = 2.0
    earnings_within_days: int = 7


@dataclass
class Watchlist:
    items: list[WatchItem] = field(default_factory=list)
    thresholds: Thresholds = field(default_factory=Thresholds)


def load_watchlist(path: Path = WATCHLIST_FILE) -> Watchlist:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    th = Thresholds(**(raw.get("thresholds") or {}))
    items = [WatchItem(**it) for it in raw.get("items") or []]
    return Watchlist(items=items, thresholds=th)
