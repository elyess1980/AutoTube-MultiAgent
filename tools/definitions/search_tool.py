"""Source search without keys: Wikipedia, arXiv, Hacker News. Not a general web search."""

import html
import json
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote, urlencode

from governance.guardrails.safety import find_injection
from tools.definitions.http import ToolError, fetch

ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV_DELAY = 3.0  # arXiv asks for at most one request every three seconds
_last_arxiv = 0.0


def search_wikipedia(query: str, limit: int, fetcher=fetch) -> list[dict]:
    params = {"action": "query", "list": "search", "srsearch": query, "srlimit": limit,
              "format": "json"}
    data = json.loads(fetcher("https://en.wikipedia.org/w/api.php?" + urlencode(params))[0])
    return [
        {"title": r["title"],
         "url": "https://en.wikipedia.org/wiki/" + quote(r["title"].replace(" ", "_")),
         "snippet": html.unescape(re.sub(r"<[^>]+>", "", r.get("snippet", "")))}
        for r in data["query"]["search"]
    ]


def search_arxiv(query: str, limit: int, fetcher=fetch) -> list[dict]:
    global _last_arxiv
    time.sleep(max(0.0, ARXIV_DELAY - (time.monotonic() - _last_arxiv)))
    words = re.findall(r"\w+", query)
    params = {"search_query": " AND ".join(f"all:{w}" for w in words), "max_results": limit}
    try:
        body = fetcher("https://export.arxiv.org/api/query?" + urlencode(params))[0]
    finally:
        _last_arxiv = time.monotonic()
    return [
        {"title": " ".join(e.findtext(ATOM + "title", "").split()),
         "url": e.findtext(ATOM + "id", "").replace("http://", "https://"),
         "snippet": " ".join(e.findtext(ATOM + "summary", "").split())[:300]}
        for e in ET.fromstring(body).findall(ATOM + "entry")
    ]


def search_hackernews(query: str, limit: int, fetcher=fetch) -> list[dict]:
    params = {"query": query, "tags": "story", "hitsPerPage": limit}
    data = json.loads(fetcher("https://hn.algolia.com/api/v1/search?" + urlencode(params))[0])
    return [{"title": h["title"], "url": h["url"], "snippet": ""}
            for h in data["hits"] if h.get("url") and h.get("title")]


SOURCES = {"wikipedia": search_wikipedia, "arxiv": search_arxiv, "hackernews": search_hackernews}


def web_search(query: str, limit: int = 5, fetcher=fetch) -> dict:
    """Return {"results": [...], "errors": [...]}. One failing source does not stop the rest."""
    query = query.strip()[:200]
    if not query:
        raise ToolError("empty query")
    results, errors = [], []
    for name, search in SOURCES.items():
        try:
            for item in search(query, limit, fetcher):
                if not find_injection(item["title"] + " " + item["snippet"]):
                    results.append({**item, "source": name})
        except (ToolError, ValueError, KeyError, ET.ParseError) as exc:
            errors.append(f"{name}: {exc}")
    return {"results": results, "errors": errors}
