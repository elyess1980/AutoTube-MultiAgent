"""Trending tech stories: Hacker News front page. A signal of interest, not a fact source."""

import json

from governance.guardrails.safety import find_injection
from tools.definitions.http import fetch

URL = "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=30"


def get_trending_topics(limit: int = 10, fetcher=fetch) -> list[dict]:
    hits = json.loads(fetcher(URL)[0])["hits"]
    stories = [
        {"title": h["title"], "url": h.get("url") or "", "points": h.get("points") or 0}
        for h in hits
        if h.get("title") and not find_injection(h["title"])
    ]
    return sorted(stories, key=lambda s: s["points"], reverse=True)[:limit]
