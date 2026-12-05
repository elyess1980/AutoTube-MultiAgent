import pytest

from database import db
from orchestration import approval
from orchestration.approval import review
from orchestration.state import VideoStatus as S


@pytest.fixture
def ready(tmp_path):
    conn = db.connect(":memory:")
    video_id = db.add_topic(conn, "How engines work")
    for status in (S.RESEARCHED, S.SCRIPTED, S.REVIEWED, S.RENDERED):
        db.set_status(conn, video_id, status)
    (tmp_path / "video.mp4").write_bytes(b"video")
    (tmp_path / "script.json").write_text('{"title": "T <x>", "sections": []}')
    return conn, video_id, tmp_path


def run(ready, *answers, interactive=True, show=lambda p: None):
    replies = iter(answers)
    return review(*ready, ask=lambda _: next(replies), show=show, interactive=interactive)


@pytest.mark.parametrize("answer", ["", "yes", "approve", "y"])
def test_only_the_exact_word_decides(ready, answer):
    assert run(ready, answer) is None
    assert db.get_status(ready[0], ready[1]) is S.RENDERED


def test_approve_then_changed_file_cannot_upload(ready):
    conn, video_id, folder = ready
    assert run(ready, "APPROVE") is S.APPROVED
    assert "APPROVE sha256=" in (folder / "reviews.log").read_text()
    (folder / "video.mp4").write_bytes(b"other")
    with pytest.raises(PermissionError):
        db.mark_uploaded(conn, video_id, *[folder / n for n in
                                          ("video.mp4", "metadata.json", "thumbnail.png")])


def test_reject_cancels_an_earlier_approval(ready):
    run(ready, "APPROVE")
    assert run(ready, "REJECT", "boring") is S.REJECTED


def test_no_terminal_no_approval(ready):
    with pytest.raises(ValueError):
        run(ready, "APPROVE", interactive=False)
    assert db.get_status(ready[0], ready[1]) is S.RENDERED


def test_file_changed_during_review_is_refused(ready):
    def decide(_):
        (ready[2] / "video.mp4").write_bytes(b"swapped")
        return "APPROVE"

    with pytest.raises(ValueError):
        review(*ready, ask=decide, show=lambda p: None, interactive=True)
    assert db.get_status(ready[0], ready[1]) is S.RENDERED


def test_missing_viewer_does_not_crash(monkeypatch, capsys, tmp_path):
    def no_app(*args, **kwargs):
        raise OSError(1155, "no application")

    monkeypatch.setattr(approval.subprocess, "run", no_app)
    monkeypatch.setattr(approval.os, "startfile", no_app, raising=False)
    approval.open_file(tmp_path / "video.mp4")
    assert "Open this file yourself" in capsys.readouterr().out
