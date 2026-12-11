"""Views, likes and comments of the uploaded videos. Read-only: no model, no money.

The numbers are the only honest judge of a topic, so the next topic choice can use them.
"""

import json
import logging
from pathlib import Path
from urllib.parse import urlencode

from tools.definitions import youtube_tool as youtube
from tools.definitions.http import ToolError

log = logging.getLogger("stats")
STATS_URL = "https://www.googleapis.com/youtube/v3/videos"
BATCH = 50  # the API takes 50 ids at most


def uploaded_ids(videos: Path) -> dict[int, str]:
    """Video number -> YouTube id, from the records the upload wrote. No network."""
    found: dict[int, str] = {}
    for record in sorted(videos.glob("*/upload.json")):
        try:
            data = json.loads(record.read_text(encoding="utf-8"))
            found[int(record.parent.name)] = data["youtube_id"]
        except (OSError, ValueError, KeyError):
            continue  # an unfinished attempt is not a published video
    return found


def fetch(ids: list[str], token: str, transport=youtube.send) -> list[dict]:
    rows: list[dict] = []
    for start in range(0, len(ids), BATCH):
        url = STATS_URL + "?" + urlencode(
            {"part": "snippet,statistics", "id": ",".join(ids[start:start + BATCH])})
        status, _, body = transport("GET", url, {"Authorization": f"Bearer {token}"}, None)
        if status != 200:
            raise ToolError(f"cannot read the statistics: HTTP {status}. Run: main.py --login")
        for item in json.loads(body).get("items", []):
            numbers = item.get("statistics", {})
            rows.append({
                "id": item["id"], "title": item["snippet"]["title"],
                "views": int(numbers.get("viewCount", 0)),
                "likes": int(numbers.get("likeCount", 0)),
                "comments": int(numbers.get("commentCount", 0)),
            })
    return rows


def report(videos: Path, token: str | None = None, transport=youtube.send) -> list[dict]:
    """One row per published video, most watched first. Writes output/stats.json."""
    found = uploaded_ids(videos)
    if not found:
        return []
    rows = fetch([found[n] for n in sorted(found)], token or youtube.access_token(transport),
                 transport)
    for row in rows:
        row["video"] = next((n for n, youtube_id in found.items() if youtube_id == row["id"]), None)
    rows.sort(key=lambda r: r["views"], reverse=True)
    (videos.parent / "stats.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    return rows
