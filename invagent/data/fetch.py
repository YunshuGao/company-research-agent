"""Read a filing / announcement / article URL and return its text (HTML or PDF)."""

from __future__ import annotations

import io
import re

import warnings

import httpx
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
from pypdf import PdfReader

# SEC inline-XBRL filings are XHTML; the HTML parser handles them fine.
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

from invagent.config import EDGAR_USER_AGENT

_MAX_CHARS = 24_000  # ~6k tokens; enough for an 8-K or a results release. Use `find` for long filings.


def _headers_for(url: str) -> dict:
    if "sec.gov" in url:
        return {"User-Agent": EDGAR_USER_AGENT}
    return {"User-Agent": "Mozilla/5.0 (invagent personal research tool)"}


def _html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
        tag.decompose()
    text = soup.get_text("\n")
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def _pdf_to_text(data: bytes, max_pages: int = 40) -> str:
    reader = PdfReader(io.BytesIO(data))
    pages = []
    for i, page in enumerate(reader.pages):
        if i >= max_pages:
            pages.append(f"[... truncated after {max_pages} of {len(reader.pages)} pages]")
            break
        pages.append(page.extract_text() or "")
    return "\n\n".join(pages).strip()


def read_document(url: str, max_chars: int = _MAX_CHARS, find: str | None = None) -> dict:
    """Fetch a URL and return cleaned text. `find` returns windows around a keyword instead of the head."""
    try:
        r = httpx.get(url, headers=_headers_for(url), timeout=40, follow_redirects=True)
        r.raise_for_status()
    except Exception as e:  # noqa: BLE001
        return {"url": url, "error": f"fetch failed: {e}"}

    ctype = r.headers.get("content-type", "").lower()
    is_pdf = "pdf" in ctype or r.content[:5] == b"%PDF-"
    try:
        text = _pdf_to_text(r.content) if is_pdf else _html_to_text(r.text)
    except Exception as e:  # noqa: BLE001
        return {"url": url, "error": f"parse failed: {e}"}

    total = len(text)
    if find:
        windows = []
        for m in re.finditer(re.escape(find), text, flags=re.IGNORECASE):
            start, end = max(0, m.start() - 1200), min(total, m.end() + 1200)
            windows.append(text[start:end])
            if len(windows) >= 4:
                break
        body = "\n\n[...]\n\n".join(windows) if windows else f"(keyword '{find}' not found)"
    else:
        body = text[:max_chars] + (f"\n\n[... truncated, {total - max_chars} more chars]" if total > max_chars else "")

    return {"url": url, "format": "pdf" if is_pdf else "html", "total_chars": total, "text": body}
