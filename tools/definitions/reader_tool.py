"""Read one public page as plain text, wrapped as untrusted data."""

from html.parser import HTMLParser

from governance.guardrails.safety import wrap_untrusted
from tools.definitions.http import ToolError, fetch

SKIP = {"script", "style", "nav", "header", "footer", "aside", "noscript", "svg", "form"}
BLOCK = {"p", "li", "h1", "h2", "h3", "h4", "br", "div", "tr"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skipping = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skipping += 1
        elif tag in BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in SKIP and self.skipping:
            self.skipping -= 1

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(data)


def html_to_text(page: str) -> str:
    parser = _Text()
    parser.feed(page)
    lines = (" ".join(line.split()) for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line)


def read_page(url: str, max_chars: int = 6000, fetcher=fetch) -> str:
    body, kind = fetcher(url)
    if kind not in ("text/html", "text/plain"):
        raise ToolError(f"unsupported content type: {kind}")
    text = body.decode("utf-8", errors="replace")
    if kind == "text/html":
        text = html_to_text(text)
    return wrap_untrusted(text, url, max_chars)
