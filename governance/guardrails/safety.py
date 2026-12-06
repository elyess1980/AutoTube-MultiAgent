"""Guardrails: untrusted web text, URLs, secrets, asset licences, sourced claims.

Pattern matching can be bypassed. The stronger defence is structural: agents never
hold the upload tool, and a human approves every video.
"""

import ipaddress
import logging
import re
import unicodedata
from urllib.parse import urlsplit

INJECTION_PATTERNS = [
    r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instructions?|rules|prompts?)\b",
    (
        r"\b(reveal|print|show|repeat|send|leak)\b.{0,40}"
        r"\b(system prompt|your instructions|api[ _-]?keys?|secrets?|tokens?|\.env)"
    ),
    r"\byou are now\b",
    r"\bnew instructions\s*:",
    r"\b(upload|publish|delete)\b.{0,30}\b(this|the|your)\b.{0,20}\b(video|channel)\b",
]
SECRET_PATTERNS = [
    r"gsk_[A-Za-z0-9]{20,}",
    r"AIza[0-9A-Za-z_\-]{30,}",
    r"ya29\.[0-9A-Za-z_\-]+",
    r"GOCSPX-[0-9A-Za-z_\-]+",
    r"(?i)bearer\s+[A-Za-z0-9._\-]{20,}",
    r"(?i)\b[A-Z0-9_]*(API_KEY|SECRET|TOKEN)\s*=\s*\S+",
]
ALLOWED_LICENSES = {"pixabay", "public-domain", "cc0", "own-work"}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cf", "Cc"))


def find_injection(text: str) -> list[str]:
    flat = " ".join(normalize(text).split())
    return [p for p in INJECTION_PATTERNS if re.search(p, flat, re.IGNORECASE)]


def wrap_untrusted(text: str, source_url: str, max_chars: int = 6000, start: int = 0) -> str:
    """Prepare web text for a model: drop suspicious sentences, neutralise tags."""
    parts = re.split(r"(?<=[.!?])\s+|\n+", normalize(text))
    kept = " ".join(p for p in parts if p and not find_injection(p))
    if find_injection(kept):  # instruction split across sentences: drop the page
        kept = ""
    kept = kept.replace("<", "&lt;").replace(">", "&gt;")[start:start + max_chars]
    url = source_url.replace('"', "%22").replace("<", "%3C").replace(">", "%3E")
    return f'<web_data source="{url}">\n{kept}\n</web_data>'


def is_safe_url(url: str) -> bool:
    """HTTPS to a public-looking host. DNS results are checked when fetching."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".")
        if parts.scheme != "https" or parts.username or parts.port not in (None, 443):
            return False
    except ValueError:
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        pass
    return "." in host and not host.endswith((".local", ".internal", ".localhost"))


def redact_secrets(text: str) -> str:
    for pattern in SECRET_PATTERNS:
        text = re.sub(pattern, "[REDACTED]", text)
    return text


class RedactingFormatter(logging.Formatter):
    """Redacts the final log line, including tracebacks."""

    def format(self, record: logging.LogRecord) -> str:
        return redact_secrets(super().format(record))


def setup_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)


def check_asset(asset: dict) -> list[str]:
    problems = []
    if asset.get("license") not in ALLOWED_LICENSES:
        problems.append("licence missing or not allowed")
    if asset.get("license") != "own-work" and not is_safe_url(asset.get("source_url", "")):
        problems.append("source URL missing or unsafe")
    return problems


def check_claims(claims: list[dict], researched_urls: set[str], news_sources: int = 2) -> list[str]:
    """Each claim: {"text": str, "sources": [url], "is_news": bool}.

    Checks that sources exist, not that they support the claim.
    """
    if not claims:
        return ["no claims listed"]
    problems = []
    for claim in claims:
        sources = set(claim.get("sources", []))
        text = claim.get("text", "")[:60]
        if not sources:
            problems.append(f"no source: {text}")
        elif sources - researched_urls:
            problems.append(f"source not from research: {text}")
        elif claim.get("is_news"):
            hosts = {(urlsplit(u).hostname or "").removeprefix("www.") for u in sources}
            if len(hosts) < news_sources:
                problems.append(f"news needs {news_sources} independent sources: {text}")
    return problems
