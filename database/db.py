"""SQLite storage: video status, duplicate topics, approval bound to the video file."""

import hashlib
import re
import sqlite3
from pathlib import Path

from governance.guardrails.safety import redact_secrets
from orchestration.state import ALLOWED_TRANSITIONS, VideoStatus

DEFAULT_DB = Path(__file__).parent / "autotube.db"
NOTE_MAX = 500  # a stored reason is one short line, never a whole log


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
            note TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    _migrate(conn)
    conn.commit()
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Add the columns a database made by an older version does not have yet."""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(videos)")}
    if "note" not in columns:
        conn.execute("ALTER TABLE videos ADD COLUMN note TEXT")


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


def _combine(digests: list[str]) -> str:
    return digests[0] if len(digests) == 1 else hashlib.sha256("".join(digests).encode()).hexdigest()


def set_status(conn: sqlite3.Connection, video_id: int, new: VideoStatus) -> None:
    """Move to a new status. Approval and upload have their own functions."""
    if new in (VideoStatus.APPROVED, VideoStatus.UPLOADED):
        raise PermissionError("use approve() or mark_uploaded()")
    _move(conn, video_id, new, None)


def approve(conn: sqlite3.Connection, video_id: int, *files: Path | str) -> None:
    """Record the human approval of exactly these files (video, then metadata)."""
    _move(conn, video_id, VideoStatus.APPROVED, _combine([file_sha256(f) for f in files]))


def require_approved(conn: sqlite3.Connection, video_id: int, *digests: str) -> str:
    row = conn.execute("SELECT approved_sha256 FROM videos WHERE id = ?", (video_id,)).fetchone()
    if row is None or row["approved_sha256"] != _combine(list(digests)):
        raise PermissionError("these files were not approved: review the video again")
    return row["approved_sha256"]


def mark_uploaded(conn: sqlite3.Connection, video_id: int, *files: Path | str) -> None:
    sha = require_approved(conn, video_id, *[file_sha256(f) for f in files])
    _move(conn, video_id, VideoStatus.UPLOADED, sha)


def fail(conn: sqlite3.Connection, video_id: int, reason: str) -> None:
    """Mark the video FAILED and keep the reason, so no work stops without a trace."""
    text = " ".join(redact_secrets(str(reason)).split())[:NOTE_MAX]
    status = get_status(conn, video_id)
    with conn:
        conn.execute("UPDATE videos SET note = ? WHERE id = ?", (text, video_id))
    if VideoStatus.FAILED in ALLOWED_TRANSITIONS[status]:
        _move(conn, video_id, VideoStatus.FAILED, None)


def all_videos(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return list(conn.execute("SELECT id, status, topic, note FROM videos ORDER BY id"))


def _move(conn: sqlite3.Connection, video_id: int, new: VideoStatus, sha: str | None) -> None:
    old = get_status(conn, video_id)
    if new not in ALLOWED_TRANSITIONS[old]:
        raise ValueError(f"illegal transition: {old} -> {new}")
    with conn:  # the reason of a failure stays; any other move clears it
        conn.execute(
            "UPDATE videos SET status = ?, approved_sha256 = ?, "
            "note = CASE WHEN ? = 'failed' THEN note ELSE NULL END WHERE id = ?",
            (new, sha, new, video_id),
        )


def retry(conn: sqlite3.Connection, video_id: int) -> None:
    """Make a FAILED video usable again. Its files stay, so the run continues where it stopped."""
    if get_status(conn, video_id) is not VideoStatus.FAILED:
        raise ValueError("only a failed video can be retried")
    _move(conn, video_id, VideoStatus.IDEA, None)


def reset_for_rewrite(conn: sqlite3.Connection, video_id: int) -> None:
    """Start the script again. Cancels any approval. Uploaded videos are never reset."""
    if get_status(conn, video_id) is VideoStatus.UPLOADED:
        raise PermissionError("this video is already uploaded")
    with conn:
        conn.execute("UPDATE videos SET status = ?, approved_sha256 = NULL WHERE id = ?",
                     (VideoStatus.IDEA, video_id))
