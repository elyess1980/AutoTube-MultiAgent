"""Upload exactly what the person approved, once, as a private video. No model is involved."""

import hashlib
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from database import db
from orchestration.approval import review
from orchestration.state import VideoStatus as S
from tools.definitions import youtube_tool as youtube
from tools.definitions.http import ToolError

log = logging.getLogger("publish")


def publish(conn, video_id: int, folder: Path, channel: str, transport=youtube.send) -> str:
    status = db.get_status(conn, video_id)
    if status is not S.APPROVED:
        raise ValueError(f"not approved (status: {status}). Run: main.py --review {video_id}")
    files = (folder / "video.mp4", folder / "metadata.json", folder / "thumbnail.png")
    if not all(f.exists() for f in files):
        raise ValueError(f"files missing. Run: main.py --review {video_id}")
    video, metadata_bytes, thumbnail = (f.read_bytes() for f in files)
    # check the very bytes that will be sent
    db.require_approved(conn, video_id, *[hashlib.sha256(data).hexdigest()
                                          for data in (video, metadata_bytes, thumbnail)])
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
    record.write_text(json.dumps({
        "state": "uploaded",
        "youtube_id": youtube_id,
        "privacy": privacy,
        "uploaded_at": datetime.now(UTC).isoformat(),
    }), encoding="utf-8")
    db.mark_uploaded(conn, video_id, *files)
    if privacy != "private":
        raise ToolError(f"WARNING: YouTube reports privacy '{privacy}'. Open YouTube Studio now")
    try:  # the video is already up: a thumbnail problem must not hide that
        youtube.set_thumbnail(token, youtube_id, thumbnail, transport)
    except ToolError as exc:
        log.warning("thumbnail not set, add %s in YouTube Studio: %s", files[2], exc)
    return youtube_id


def review_and_publish(conn, video_id: int, folder: Path, channel: str, reviewer=review,
                       publisher=publish) -> str | None:
    """Upload only if the person has just typed APPROVE. Returns the YouTube id."""
    status = reviewer(conn, video_id, folder)
    print(f"Status: {db.get_status(conn, video_id)}")
    if status is not S.APPROVED:
        return None
    print("Uploading as PRIVATE... do not close this window.")
    return publisher(conn, video_id, folder, channel)


def upload_status(folder: Path) -> dict | None:
    """Return the parsed upload.json record for a video folder, or None."""
    record = folder / "upload.json"
    if not record.exists():
        return None
    return json.loads(record.read_text(encoding="utf-8"))


def publish_approved(conn, video_id: int, folder: Path, channel: str,
                     transport=youtube.send) -> str | None:
    """Publish only if the video is already in APPROVED status."""
    if db.get_status(conn, video_id) is not S.APPROVED:
        return None
    return publish(conn, video_id, folder, channel, transport)
