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


def test_failure_reason_is_kept(conn):
    video_id = db.add_topic(conn, "How do tides work?")
    db.fail(conn, video_id, "script is 600 words, need 870 to 1370")
    assert db.get_status(conn, video_id) is S.FAILED
    assert "870" in db.all_videos(conn)[0]["note"]


def test_failure_reason_is_one_short_line(conn):
    video_id = db.add_topic(conn, "How do tides work?")
    db.fail(conn, video_id, "line one\nline two " + "x" * 900)
    note = db.all_videos(conn)[0]["note"]
    assert len(note) <= db.NOTE_MAX and "\n" not in note


def test_reason_is_cleared_when_the_video_moves_on(conn, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"video")
    video_id = rendered(conn)
    db.fail(conn, video_id, "render stopped")
    assert db.all_videos(conn)[0]["note"]
    db.reset_for_rewrite(conn, video_id)
    for status in (S.RESEARCHED, S.SCRIPTED, S.REVIEWED):
        db.set_status(conn, video_id, status)
    assert db.all_videos(conn)[0]["note"] is None


def test_a_failed_video_can_be_retried(conn):
    video_id = db.add_topic(conn, "How do tides work?")
    db.fail(conn, video_id, "the sources gave too few facts")
    db.retry(conn, video_id)
    assert db.get_status(conn, video_id) is S.IDEA
    assert db.all_videos(conn)[0]["note"] is None


def test_an_uploaded_video_cannot_be_retried(conn, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"video")
    video_id = rendered(conn)
    db.approve(conn, video_id, video)
    db.mark_uploaded(conn, video_id, video)
    with pytest.raises(ValueError):
        db.retry(conn, video_id)
