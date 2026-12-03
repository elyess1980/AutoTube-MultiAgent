"""Pixabay videos: 24 h search cache (API rule), local download, licence record."""

import hashlib
import json
import os
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from governance.guardrails.safety import check_asset
from tools.definitions.http import ToolError, fetch

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / "output" / "cache"
CLIPS_DIR = ROOT / "output" / "clips"
CACHE_SECONDS = 24 * 3600
MAX_CLIP_BYTES = 80_000_000


def search_videos(query: str, limit: int = 5, fetcher=fetch, cache_dir: Path = CACHE_DIR) -> list:
    query = " ".join(query.split())[:100]
    cache_file = cache_dir / (hashlib.sha256(f"{query}|{limit}".encode()).hexdigest() + ".json")
    if cache_file.exists() and time.time() - cache_file.stat().st_mtime < CACHE_SECONDS:
        return json.loads(cache_file.read_text(encoding="utf-8"))
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key:
        raise ToolError("PIXABAY_API_KEY is missing")
    params = {"key": key, "q": query, "per_page": max(3, limit), "safesearch": "true"}
    data = json.loads(fetcher("https://pixabay.com/api/videos/?" + urlencode(params))[0])
    clips = []
    for hit in data.get("hits", []):
        sizes = [v for v in hit.get("videos", {}).values()
                 if v.get("url") and 0 < v.get("width", 0) <= 1920]
        if not sizes:
            continue
        best = max(sizes, key=lambda v: v["width"])
        clips.append({"id": int(hit["id"]), "download_url": best["url"], "width": best["width"],
                      "height": best.get("height"), "duration": hit.get("duration"),
                      "author": hit.get("user"), "source_url": hit.get("pageURL"),
                      "tags": hit.get("tags"), "license": "pixabay"})
    clips = clips[:limit]
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(clips), encoding="utf-8")
    return clips


def download_clip(clip: dict, fetcher=fetch, clips_dir: Path = CLIPS_DIR) -> Path:
    problems = check_asset(clip)
    if problems:
        raise ToolError("; ".join(problems))
    host = urlsplit(clip["download_url"]).hostname or ""
    if host != "pixabay.com" and not host.endswith(".pixabay.com"):
        raise ToolError("download host is not Pixabay")
    clips_dir.mkdir(parents=True, exist_ok=True)
    target = clips_dir / f"pixabay_{int(clip['id'])}.mp4"
    if not target.exists():
        body, kind = fetcher(clip["download_url"], max_bytes=MAX_CLIP_BYTES)
        if not kind.startswith("video/") and kind != "application/octet-stream":
            raise ToolError(f"not a video: {kind}")
        partial = target.with_suffix(".part")
        partial.write_bytes(body)
        partial.replace(target)
    target.with_suffix(".json").write_text(json.dumps(clip, indent=2), encoding="utf-8")
    return target
