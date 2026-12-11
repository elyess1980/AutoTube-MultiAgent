"""Signals of interest, never fact sources: recent popular YouTube videos, Hacker News."""

import html
import json
import os
import re
import xml.etree.ElementTree as ET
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
BLOCKED = r"\b(s[e*]+x|sexual|vagina|vulva|penis|porn|nude|giveaway|crypto|casino|election|insurance|loans?|mortgage|invest(ing|ment)?|gta|trailer|exam)\b"


def is_suitable(title: str) -> bool:
    """Mostly Latin letters and no blocked word. A coarse filter, not language detection."""
    letters = [c for c in title if c.isalpha()]
    latin = sum(c.isascii() for c in letters)
    return bool(letters) and latin / len(letters) > 0.9 and not re.search(BLOCKED, title, re.IGNORECASE)


def get_youtube_trends(limit: int = 15, days: int = 7, fetcher=fetch) -> list[dict]:
    """Most viewed medium-length "how it works" videos published in the last days.

    YouTube has no official trending chart for this, so this is an approximation.
    """
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not key:
        raise ToolError("YOUTUBE_API_KEY is missing")
    since = (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    search = {"part": "snippet", "type": "video", "order": "viewCount", "publishedAfter": since,
              "q": "how it works explained|how does it work",
              "videoDuration": "medium", "relevanceLanguage": "en", "regionCode": "US",
              "safeSearch": "strict", "maxResults": 50, "key": key}
    found = json.loads(fetcher(YOUTUBE + "search?" + urlencode(search))[0])
    ids = [item["id"]["videoId"] for item in found.get("items", [])]
    if not ids:
        return []
    details = {"part": "snippet,statistics", "id": ",".join(ids), "key": key}
    data = json.loads(fetcher(YOUTUBE + "videos?" + urlencode(details))[0])
    videos = []
    for item in data.get("items", []):
        title = html.unescape(item["snippet"]["title"])
        language = item["snippet"].get("defaultAudioLanguage", "en")
        if language.startswith("en") and is_suitable(title) and not find_injection(title):
            videos.append({"title": title,
                           "views": int(item.get("statistics", {}).get("viewCount", 0)),
                           "url": "https://www.youtube.com/watch?v=" + item["id"]})
    return sorted(videos, key=lambda v: v["views"], reverse=True)[:limit]


CATEGORIES = ("28", "27")  # YouTube categories: Science & Technology, Education


def _video_rows(ids: list[str], key: str, fetcher) -> list[dict]:
    """Title, views and link of videos in English whose title passes the filters."""
    videos = []
    for start in range(0, len(ids), 50):  # the API takes 50 ids at most
        details = {"part": "snippet,statistics", "id": ",".join(ids[start:start + 50]), "key": key}
        data = json.loads(fetcher(YOUTUBE + "videos?" + urlencode(details))[0])
        for item in data.get("items", []):
            title = html.unescape(item["snippet"]["title"])
            language = item["snippet"].get("defaultAudioLanguage", "en")
            if language.startswith("en") and is_suitable(title) and not find_injection(title):
                videos.append({"title": title,
                               "views": int(item.get("statistics", {}).get("viewCount", 0)),
                               "url": "https://www.youtube.com/watch?v=" + item["id"]})
    return videos


def get_youtube_trends_wide(limit: int = 20, days: int = 7, fetcher=fetch) -> list[dict]:
    """Most viewed medium-length videos of the last days in the Science & Technology and
    Education categories (US, English). Wider than get_youtube_trends: no phrase is required,
    so it also holds videos that are not explainers; the topic prompt keeps the explainers."""
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not key:
        raise ToolError("YOUTUBE_API_KEY is missing")
    since = (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids: list[str] = []
    for category in CATEGORIES:
        search = {"part": "snippet", "type": "video", "order": "viewCount",
                  "publishedAfter": since, "videoCategoryId": category,
                  "videoDuration": "medium", "relevanceLanguage": "en", "regionCode": "US",
                  "safeSearch": "strict", "maxResults": 50, "key": key}
        found = json.loads(fetcher(YOUTUBE + "search?" + urlencode(search))[0])
        ids += [item["id"]["videoId"] for item in found.get("items", [])]
    ids = list(dict.fromkeys(ids))
    if not ids:
        return []
    return sorted(_video_rows(ids, key, fetcher), key=lambda v: v["views"], reverse=True)[:limit]


FEEDS = ("https://feeds.bbci.co.uk/news/technology/rss.xml",
         "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml")


def get_news_headlines(limit: int = 30, fetcher=fetch) -> list[dict]:
    """Technology and science headlines from public RSS feeds. Titles only, never read as facts.

    A feed that fails is skipped; all of them failing is an error."""
    titles, failures = [], 0
    for url in FEEDS:
        try:
            body = fetcher(url)[0]
            if b"<!DOCTYPE" in body.upper() or b"<!ENTITY" in body.upper():
                raise ToolError("feed refused: it declares entities")
            for item in ET.fromstring(body).iter("item"):
                title = html.unescape((item.findtext("title") or "").strip())
                if title and is_suitable(title) and not find_injection(title):
                    titles.append({"title": title})
        except (ToolError, ET.ParseError):
            failures += 1
    if failures == len(FEEDS):
        raise ToolError("no news feed could be read")
    return list({t["title"]: t for t in titles}.values())[:limit]
