import pytest

from agents import schemas as sc
from agents.specialists.research_agent.agent import rate_topics
from database import db
from orchestration.guided import new_video
from orchestration.state import VideoStatus as S


def test_easy_visual_topic_comes_first_and_unrated_last():
    class Router:
        def ask(self, *args, **kwargs):
            rate = lambda n, d, v: sc.RatedTopic(number=n, french="f", difficulty=d,
                                                 visuals=v, reason="r")
            return sc.RatedTopics(topics=[rate(1, "difficile", 3), rate(2, "facile", 9)])

    rated = rate_topics(Router(), ["Hard", "Easy", "Forgotten"])
    assert [r["topic"] for r in rated] == ["Easy", "Hard", "Forgotten"]
    assert rated[0]["visuals"] == 5


def run(tmp_path, answer, reviewed=True):
    conn = db.connect(":memory:")
    steps = []

    def write(video_id, folder):
        steps.append("write")
        db.set_status(conn, video_id, S.RESEARCHED)
        db.set_status(conn, video_id, S.SCRIPTED)
        if reviewed:
            db.set_status(conn, video_id, S.REVIEWED)
        return [] if reviewed else ["unsupported claim"]

    code = new_video(
        conn, tmp_path, "C", suggest=lambda: ["How engines work"],
        rate=lambda t: [{"topic": t[0], "score": 5, "french": "", "difficulty": "facile",
                         "visuals": 4, "reason": "r"}],
        write=write, render=lambda *a: steps.append("render"),
        publish_gate=lambda *a: steps.append("gate"), ask=lambda _: answer, say=lambda _: None)
    return code, steps


@pytest.mark.parametrize("answer", ["0", "", "7", "oui"])
def test_nothing_happens_without_a_valid_choice(tmp_path, answer):
    assert run(tmp_path, answer) == (0, [])


def test_full_cycle_ends_at_the_human_gate(tmp_path):
    assert run(tmp_path, "1") == (0, ["write", "render", "gate"])


def test_failed_script_check_stops_before_the_video(tmp_path):
    assert run(tmp_path, "1", reviewed=False) == (1, ["write"])


def test_an_unfinished_video_is_resumed_without_new_suggestions(tmp_path):
    conn = db.connect(":memory:")
    video_id = db.add_topic(conn, "How 3D printing works")
    steps = []

    def write(vid, folder):
        steps.append(("write", vid))
        for status in (S.RESEARCHED, S.SCRIPTED, S.REVIEWED):
            db.set_status(conn, vid, status)
        return []

    code = new_video(conn, tmp_path, "C", suggest=lambda: pytest.fail("must not suggest"),
                     rate=None, write=write, render=lambda *a: steps.append("render"),
                     publish_gate=lambda *a: None, ask=lambda _: "o", say=lambda _: None)
    assert code == 0 and steps == [("write", video_id), "render"]
