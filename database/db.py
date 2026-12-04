"""SQLite storage: video status, duplicate topics, approval bound to the video file."""

import hashlib
import re
import sqlite3
from pathlib import Path

from orchestration.state import ALLOWED_TRANSITIONS, VideoStatus

DEFAULT_DB = Path(__file__).parent / "autotube.db"


def connect(path: Path | str = DEFAULT_DB) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE IF NOT EXISTS videos (
            id INTEGER PRIMARY KEY,
            topic TEXT NOT NULL,
            topic_key TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL,
            approved_sha256 TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    conn.commit()
    return conn


def topic_key(topic: str) -> str:
    """Ignore case, punctuation and spacing. Similar meaning is not detected."""
    return " ".join(re.findall(r"[a-z0-9]+", topic.lower()))


def add_topic(conn: sqlite3.Connection, topic: str) -> int:
    key = topic_key(topic)
    if not key:
        raise ValueError("empty topic")
    try:
        with conn:
            cur = conn.execute(
                "INSERT INTO videos (topic, topic_key, status) VALUES (?, ?, ?)",
                (topic.strip(), key, VideoStatus.IDEA),
            )
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"duplicate topic: {topic}") from exc
    return cur.lastrowid


def get_status(conn: sqlite3.Connection, video_id: int) -> VideoStatus:
    row = conn.execute("SELECT status FROM videos WHERE id = ?", (video_id,)).fetchone()
    if row is None:
        raise ValueError(f"unknown video: {video_id}")
    return VideoStatus(row["status"])


def file_sha256(path: Path | str) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def set_status(conn: sqlite3.Connection, video_id: int, new: VideoStatus) -> None:
    """Move to a new status. Approval and upload have their own functions."""
    if new in (VideoStatus.APPROVED, VideoStatus.UPLOADED):
        raise PermissionError("use approve() or mark_uploaded()")
    _move(conn, video_id, new, None)


def approve(conn: sqlite3.Connection, video_id: int, video_file: Path | str) -> None:
    """Record the human approval of exactly this file."""
    _move(conn, video_id, VideoStatus.APPROVED, file_sha256(video_file))


def mark_uploaded(conn: sqlite3.Connection, video_id: int, video_file: Path | str) -> None:
    row = conn.execute("SELECT approved_sha256 FROM videos WHERE id = ?", (video_id,)).fetchone()
    if row is None or row["approved_sha256"] != file_sha256(video_file):
        raise PermissionError("this file was not approved")
    _move(conn, video_id, VideoStatus.UPLOADED, row["approved_sha256"])


def _move(conn: sqlite3.Connection, video_id: int, new: VideoStatus, sha: str | None) -> None:
    old = get_status(conn, video_id)
    if new not in ALLOWED_TRANSITIONS[old]:
        raise ValueError(f"illegal transition: {old} -> {new}")
    with conn:
        conn.execute(
            "UPDATE videos SET status = ?, approved_sha256 = ? WHERE id = ?",
            (new, sha, video_id),
        )


def reset_for_rewrite(conn: sqlite3.Connection, video_id: int) -> None:
    """Start the script again. Cancels any approval. Uploaded videos are never reset."""
    if get_status(conn, video_id) is VideoStatus.UPLOADED:
        raise PermissionError("this video is already uploaded")
    with conn:
        conn.execute("UPDATE videos SET status = ?, approved_sha256 = NULL WHERE id = ?",
                     (VideoStatus.IDEA, video_id))
