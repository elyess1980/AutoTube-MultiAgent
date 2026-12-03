import pytest

from database import db
from orchestration.graph import build_graph
from orchestration.state import VideoStatus as S
from tests.fakes import QUOTE_A, QUOTE_B, FakeRouter
from tools import registry


@pytest.fixture(autouse=True)
def offline_tools(monkeypatch):
    results = [{"url": u, "title": "t", "snippet": "s"}
               for u in ("https://a.org/1", "https://b.org/2")]
    monkeypatch.setitem(registry.TOOLS, "web_search",
                        lambda q, n: {"results": results, "errors": []})
    monkeypatch.setitem(registry.TOOLS, "read_page",
                        lambda url, n: QUOTE_A if "a.org" in url else QUOTE_B)


def run(router, tmp_path):
    conn = db.connect(":memory:")
    video_id = db.add_topic(conn, "How language models work")
    out = build_graph(router, conn).invoke(
        {"video_id": video_id, "topic": "How language models work",
         "folder": str(tmp_path), "problems": []})
    return conn, video_id, out


def test_script_is_reviewed_and_invented_facts_dropped(tmp_path):
    conn, video_id, out = run(FakeRouter(), tmp_path)
    assert out["problems"] == []
    assert db.get_status(conn, video_id) is S.REVIEWED
    assert "not on the page" not in (tmp_path / "facts.json").read_text()
    assert "https://a.org/1" in (tmp_path / "script.md").read_text()


def test_revision_then_pass(tmp_path):
    router = FakeRouter(["revise"])
    _, _, out = run(router, tmp_path)
    assert out["problems"] == []
    assert router.calls.count("Section") == 7


def test_revisions_are_bounded_and_status_stays(tmp_path):
    router = FakeRouter(["revise"] * 50)
    conn, video_id, out = run(router, tmp_path)
    assert out["problems"]
    assert router.calls.count("Section") == 6 + 6 * 2
    assert db.get_status(conn, video_id) is S.SCRIPTED


def test_resume_does_not_repeat_finished_work(tmp_path):
    conn, video_id, _ = run(FakeRouter(["revise"] * 50), tmp_path)
    again = FakeRouter()
    build_graph(again, conn).invoke(
        {"video_id": video_id, "topic": "x", "folder": str(tmp_path), "problems": []})
    assert set(again.calls) == {"Review"}
    assert db.get_status(conn, video_id) is S.REVIEWED
