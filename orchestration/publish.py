"""Upload exactly what the person approved, once, as a private video. No model is involved."""

import hashlib
import json
from pathlib import Path

from database import db
from orchestration.state import VideoStatus as S
from tools.definitions import youtube_tool as youtube
from tools.definitions.http import ToolError


def publish(conn, video_id: int, folder: Path, channel: str, transport=youtube.send) -> str:
    status = db.get_status(conn, video_id)
    if status is not S.APPROVED:
        raise ValueError(f"not approved (status: {status}). Run: main.py --review {video_id}")
    files = (folder / "video.mp4", folder / "metadata.json")
    video, metadata_bytes = (f.read_bytes() for f in files)
    # check the very bytes that will be sent
    db.require_approved(conn, video_id, hashlib.sha256(video).hexdigest(),
                        hashlib.sha256(metadata_bytes).hexdigest())
    record = folder / "upload.json"
    if record.exists():
        raise ValueError("an upload was already attempted. Look in YouTube Studio; delete "
                         f"{record} only if the video is not there")
    token = youtube.access_token(transport)
    youtube.require_channel(token, channel, transport)
    record.write_text(json.dumps({"state": "attempted"}), encoding="utf-8")
    result = youtube.upload_private(token, video, json.loads(metadata_bytes), transport)
    youtube_id = result.get("id")
    if not youtube_id:
        raise ToolError("no video id in the answer: check YouTube Studio")
    privacy = result.get("status", {}).get("privacyStatus")
    record.write_text(json.dumps({"state": "uploaded", "youtube_id": youtube_id,
                                  "privacy": privacy}), encoding="utf-8")
    db.mark_uploaded(conn, video_id, *files)
    if privacy != "private":
        raise ToolError(f"WARNING: YouTube reports privacy '{privacy}'. Open YouTube Studio now")
    return youtube_id
