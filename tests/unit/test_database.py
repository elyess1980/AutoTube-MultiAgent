import pytest

from database import db
from orchestration.state import VideoStatus as S


@pytest.fixture
def conn():
    connection = db.connect(":memory:")
    yield connection
    connection.close()


def rendered(conn):
    video_id = db.add_topic(conn, "How do language models work?")
    for status in (S.RESEARCHED, S.SCRIPTED, S.REVIEWED, S.RENDERED):
        db.set_status(conn, video_id, status)
    return video_id


def test_duplicate_topic_is_refused(conn):
    db.add_topic(conn, "What is a GPU?")
    with pytest.raises(ValueError):
        db.add_topic(conn, "  what is a gpu ")


def test_cannot_upload_without_approval(conn, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"video")
    video_id = rendered(conn)
    with pytest.raises(PermissionError):
        db.mark_uploaded(conn, video_id, video)
    with pytest.raises(PermissionError):
        db.set_status(conn, video_id, S.UPLOADED)


def test_changed_file_cancels_approval(conn, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"video")
    video_id = rendered(conn)
    db.approve(conn, video_id, video)
    video.write_bytes(b"changed")
    with pytest.raises(PermissionError):
        db.mark_uploaded(conn, video_id, video)


def test_approved_file_uploads_only_once(conn, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"video")
    video_id = rendered(conn)
    db.approve(conn, video_id, video)
    db.mark_uploaded(conn, video_id, video)
    assert db.get_status(conn, video_id) is S.UPLOADED
    with pytest.raises(ValueError):
        db.mark_uploaded(conn, video_id, video)
