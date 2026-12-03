"""Signals of interest, never fact sources: recent popular YouTube videos, Hacker News."""

import html
import json
import os
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from governance.guardrails.safety import find_injection
from tools.definitions.http import ToolError, fetch

URL = "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=30"


def get_trending_topics(limit: int = 10, fetcher=fetch) -> list[dict]:
    hits = json.loads(fetcher(URL)[0])["hits"]
    stories = [
        {"title": h["title"], "url": h.get("url") or "", "points": h.get("points") or 0}
        for h in hits
        if h.get("title") and not find_injection(h["title"])
    ]
    return sorted(stories, key=lambda s: s["points"], reverse=True)[:limit]


YOUTUBE = "https://www.googleapis.com/youtube/v3/"


def get_youtube_trends(limit: int = 15, days: int = 7, fetcher=fetch) -> list[dict]:
    """Most viewed medium-length science and tech videos published in the last days.

    YouTube has no official tech trending chart, so this is an approximation.
    """
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not key:
        raise ToolError("YOUTUBE_API_KEY is missing")
    since = (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    search = {"part": "snippet", "type": "video", "order": "viewCount", "publishedAfter": since,
              "q": "AI|technology|science explained", "videoCategoryId": "28",
              "videoDuration": "medium", "relevanceLanguage": "en", "regionCode": "US",
              "maxResults": 25, "key": key}
    found = json.loads(fetcher(YOUTUBE + "search?" + urlencode(search))[0])
    ids = [item["id"]["videoId"] for item in found.get("items", [])]
    if not ids:
        return []
    details = {"part": "snippet,statistics", "id": ",".join(ids), "key": key}
    data = json.loads(fetcher(YOUTUBE + "videos?" + urlencode(details))[0])
    videos = []
    for item in data.get("items", []):
        title = html.unescape(item["snippet"]["title"])
        if not find_injection(title):
            videos.append({"title": title,
                           "views": int(item.get("statistics", {}).get("viewCount", 0)),
                           "url": "https://www.youtube.com/watch?v=" + item["id"]})
    return sorted(videos, key=lambda v: v["views"], reverse=True)[:limit]
