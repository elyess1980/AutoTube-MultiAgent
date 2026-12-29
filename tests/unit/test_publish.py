import json

import pytest
from PIL import Image

from database import db
from orchestration.approval import review
from orchestration.publish import (
    publish,
    publish_approved,
    review_and_publish,
    upload_status,
)
from orchestration.state import VideoStatus as S
from tools.definitions import youtube_tool as youtube
from tools.definitions.http import ToolError
from tools.definitions.thumbnail_tool import headline


class FakeGoogle:
    def __init__(self, channel="Inside The How"):
        self.channel, self.calls = channel, []

    def __call__(self, method, url, headers, body=None):
        self.calls.append((method, url, body))
        if url == youtube.TOKEN_URL:
            return 200, {}, b'{"access_token": "a"}'
        if url == youtube.CHANNELS_URL:
            return 200, {}, json.dumps({"items": [{"snippet": {"title": self.channel}}]}).encode()
        if method == "POST":
            return 200, {"Location": "https://www.googleapis.com/upload/session"}, b""
        return 200, {}, b'{"id": "abc", "status": {"privacyStatus": "private"}}'


@pytest.fixture
def approved(tmp_path, monkeypatch):
    (tmp_path / "client.json").write_text('{"installed": {"client_id": "i", "client_secret": "s"}}')
    (tmp_path / "token.json").write_text('{"refresh_token": "r"}')
    monkeypatch.setattr(youtube, "CLIENT_FILE", tmp_path / "client.json")
    monkeypatch.setattr(youtube, "TOKEN_FILE", tmp_path / "token.json")
    conn = db.connect(":memory:")
    video_id = db.add_topic(conn, "How engines work")
    for status in (S.RESEARCHED, S.SCRIPTED, S.REVIEWED, S.RENDERED):
        db.set_status(conn, video_id, status)
    (tmp_path / "video.mp4").write_bytes(b"video")
    (tmp_path / "script.json").write_text(json.dumps({"title": "T", "sections": [
        {"claims": [{"text": "c", "fact_ids": ["F1"]}]}]}))
    (tmp_path / "facts.json").write_text(json.dumps([{"id": "F1", "url": "https://a.org/x"}]))
    review(conn, video_id, tmp_path, ask=lambda _: "APPROVE", show=lambda p: None,
           interactive=True)
    return conn, video_id, tmp_path


def test_upload_is_private_disclosed_and_only_once(approved):
    google = FakeGoogle()
    assert publish(*approved, "Inside The How", google) == "abc"
    sent = json.loads(google.calls[2][2])
    assert sent["status"] == {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                              "containsSyntheticMedia": True}
    assert "https://a.org/x" in sent["snippet"]["description"]
    assert google.calls[3][2] == b"video"
    assert "videoId=abc" in google.calls[4][1]
    assert google.calls[4][2] == (approved[2] / "thumbnail.png").read_bytes()
    assert db.get_status(approved[0], approved[1]) is S.UPLOADED
    with pytest.raises(ValueError):
        publish(*approved, "Inside The How", google)


@pytest.mark.parametrize("name", ["video.mp4", "metadata.json", "thumbnail.png"])
def test_changed_file_is_never_sent(approved, name):
    (approved[2] / name).write_bytes(b"changed")
    google = FakeGoogle()
    with pytest.raises(PermissionError):
        publish(*approved, "Inside The How", google)
    assert google.calls == []


def test_wrong_channel_uploads_nothing(approved):
    google = FakeGoogle("elyess jelassi")
    with pytest.raises(ToolError):
        publish(*approved, "Inside The How", google)
    assert not any("upload/youtube" in call[1] for call in google.calls)
    assert db.get_status(approved[0], approved[1]) is S.APPROVED


def test_interrupted_upload_is_not_repeated_blindly(approved):
    class Broken(FakeGoogle):
        def __call__(self, method, url, headers, body=None):
            if method == "PUT":
                raise ToolError("network error")
            return super().__call__(method, url, headers, body)

    with pytest.raises(ToolError):
        publish(*approved, "Inside The How", Broken())
    with pytest.raises(ValueError, match="already attempted"):
        publish(*approved, "Inside The How", FakeGoogle())


def test_refused_thumbnail_does_not_hide_the_upload(approved):
    class Unverified(FakeGoogle):
        def __call__(self, method, url, headers, body=None):
            if url.startswith(youtube.THUMBNAIL_URL):
                return 403, {}, b"forbidden"
            return super().__call__(method, url, headers, body)

    assert publish(*approved, "Inside The How", Unverified()) == "abc"
    assert db.get_status(approved[0], approved[1]) is S.UPLOADED


def test_thumbnail_headline_and_size(approved):
    assert headline("How Neural Networks Learn Patterns: From A to B") == (
        "How Neural Networks Learn Patterns")
    with Image.open(approved[2] / "thumbnail.png") as picture:
        assert picture.size == (1280, 720)
    assert (approved[2] / "thumbnail.png").stat().st_size < 2_000_000


@pytest.mark.parametrize("answer,uploads", [("APPROVE", 1), ("REJECT", 0), ("", 0)])
def test_upload_follows_only_a_fresh_approval(approved, answer, uploads):
    sent = []

    def person(conn, video_id, folder):  # video starts as already approved
        replies = iter([answer, "reason"])
        return review(conn, video_id, folder, ask=lambda _: next(replies), show=lambda p: None,
                      interactive=True)

    review_and_publish(*approved, "Inside The How", person, lambda *a: sent.append(a) or "id")
    assert len(sent) == uploads


def test_headline_keeps_a_whole_phrase_and_never_ends_on_a_connector():
    assert headline("How 3D Printing Builds Objects Layer by Layer: The Science") == (
        "How 3D Printing Builds Objects Layer by Layer")
    assert headline("Inside a Modern Air Conditioner: How Heat Moves From Inside to Outside") == (
        "Inside a Modern Air Conditioner")
    assert not headline("One Two Three Four Five Six Seven Eight Nine of Ten").endswith(" of")


def test_env_var_credentials_work_without_json_files(approved, monkeypatch):
    conn, video_id, tmp_path = approved
    (tmp_path / "client.json").unlink()
    (tmp_path / "token.json").unlink()
    monkeypatch.setenv("YOUTUBE_CLIENT_ID", "env-id")
    monkeypatch.setenv("YOUTUBE_CLIENT_SECRET", "env-secret")
    monkeypatch.setenv("YOUTUBE_REFRESH_TOKEN", "env-refresh")
    google = FakeGoogle()
    assert publish(conn, video_id, tmp_path, "Inside The How", google) == "abc"
    status = upload_status(tmp_path)
    assert status is not None
    assert status["state"] == "uploaded"
    assert status["youtube_id"] == "abc"
    assert "uploaded_at" in status


def test_publish_approved_requires_approved_status(approved):
    conn, video_id, tmp_path = approved
    assert upload_status(tmp_path) is None
    db.set_status(conn, video_id, S.RENDERED)
    google = FakeGoogle()
    assert publish_approved(conn, video_id, tmp_path, "Inside The How", google) is None
    assert google.calls == []
    review(conn, video_id, tmp_path, ask=lambda _: "APPROVE", show=lambda p: None,
           interactive=True)
    assert publish_approved(conn, video_id, tmp_path, "Inside The How", google) == "abc"
