"""One safe way to fetch: HTTPS, public addresses only, redirects checked, size limit."""

import ipaddress
import os
import socket
import ssl
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import truststore

from governance.guardrails.safety import is_safe_url

MAX_BYTES = 2_000_000


class ToolError(Exception):
    """A tool failed. Messages never contain query strings or keys."""


def assert_public(url: str) -> None:
    if not is_safe_url(url):
        raise ToolError("unsafe URL refused")
    host = urlsplit(url).hostname
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        raise ToolError(f"cannot resolve {host}") from None
    if not all(ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos):
        raise ToolError(f"{host} resolves to a non-public address")


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        assert_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def tls_context() -> ssl.SSLContext:
    """Verify certificates the way the operating system does. Never disable this."""
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def fetch(url: str, max_bytes: int = MAX_BYTES) -> tuple[bytes, str]:
    """Return (body, content type)."""
    assert_public(url)
    contact = os.environ.get("CONTACT_EMAIL", "").strip()
    agent = "AutoTube-MultiAgent/0.1 (personal project" + (f"; {contact})" if contact else ")")
    request = urllib.request.Request(url, headers={"User-Agent": agent})
    host = urlsplit(url).hostname
    try:
        opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=tls_context()), _CheckedRedirect
        )
        with opener.open(request, timeout=30) as response:
            body = response.read(max_bytes + 1)
            kind = response.headers.get_content_type()
    except urllib.error.HTTPError as exc:
        raise ToolError(f"{host} answered HTTP {exc.code}") from None
    except (OSError, ValueError) as exc:
        reason = type(getattr(exc, "reason", exc)).__name__
        raise ToolError(f"{host} request failed: {reason}") from None
    if len(body) > max_bytes:
        raise ToolError(f"{host} response too large")
    return body, kind
