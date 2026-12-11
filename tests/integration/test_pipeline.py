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
                        lambda url, n, start=0: QUOTE_A if "a.org" in url else QUOTE_B)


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
    assert set(again.calls) == {"Review", "ScriptReview"}
    assert db.get_status(conn, video_id) is S.REVIEWED


def test_too_short_script_is_not_accepted(tmp_path):
    from agents import schemas as sc

    class Short(FakeRouter):
        def ask(self, system, user, schema, **kwargs):
            out = super().ask(system, user, schema, **kwargs)
            if schema is sc.Section:
                out.narration = "word. " * 135
            return out

    conn, video_id, out = run(Short(), tmp_path)
    assert out["problems"] == ["script is 810 words, need 870 to 1370"]
    assert db.get_status(conn, video_id) is S.SCRIPTED


class Editor(FakeRouter):
    """Final editor that complains a given number of times."""

    def __init__(self, complaints, missing=False):
        super().__init__()
        self.complaints, self.missing = complaints, missing

    def ask(self, system, user, schema, **kwargs):
        from agents import schemas as sc

        out = super().ask(system, user, schema, **kwargs)
        if schema is sc.ScriptReview and self.complaints:
            self.complaints -= 1
            if self.missing:
                return sc.ScriptReview(missing_concepts=["backpropagation"], issues=[])
            return sc.ScriptReview(missing_concepts=[],
                                   issues=[sc.Issue(section=2, problem="repeats section 1",
                                                   accuracy=False)])
        return out


def test_final_editor_triggers_one_rewrite(tmp_path):
    router = Editor(1)
    _, _, out = run(router, tmp_path)
    assert out["problems"] == []
    assert router.calls.count("Section") == 7


def test_missing_concept_is_shown_not_blocking(tmp_path):
    conn, video_id, out = run(Editor(5, missing=True), tmp_path)
    assert out["problems"] == []
    assert db.get_status(conn, video_id) is S.REVIEWED
    assert "WARNING: script: concept not explained: backpropagation" in (
        tmp_path / "script.md").read_text()


def test_regenerate_keeps_old_attempt_and_resets(tmp_path):
    from orchestration.graph import archive_attempt

    conn, video_id, _ = run(FakeRouter(), tmp_path)
    old = archive_attempt(tmp_path)
    db.reset_for_rewrite(conn, video_id)
    assert (old / "script.md").exists() and not (tmp_path / "script.md").exists()
    assert db.get_status(conn, video_id) is S.IDEA


def test_repetition_and_one_fact_one_section():
    from agents.schemas import Outline, PlannedSection
    from agents.specialists.review_agent.agent import repeated_sentences
    from agents.specialists.writer_agent.agent import plan

    line = "A network changes its weights to make smaller errors over time."
    assert repeated_sentences([line, "Other. " + line])[0][0] == 2

    class Planner:
        def ask(self, *args, **kwargs):
            part = PlannedSection(heading="h", goal="g", fact_ids=["F1", "F1", "F2"])
            return Outline(title="t", sections=[part, part.model_copy()])

    sections = plan(Planner(), "t", [], []).sections
    assert sections[0].fact_ids == ["F1", "F2"] and sections[1].fact_ids == []


def test_final_editor_rounds_are_bounded(tmp_path):
    router = Editor(50)
    conn, video_id, out = run(router, tmp_path)
    from orchestration.graph import FINAL_ROUNDS

    assert router.calls.count("ScriptReview") == FINAL_ROUNDS + 1
    assert router.calls.count("Section") == 6 + FINAL_ROUNDS  # one rewrite per round
    assert out["problems"] == []  # a style problem is shown to the person, it does not block
    assert db.get_status(conn, video_id) is S.REVIEWED
    assert "WARNING: section 2: repeats section 1" in (tmp_path / "script.md").read_text()


def test_accuracy_problem_that_cannot_be_deleted_blocks(tmp_path):
    class Wrong(FakeRouter):
        def ask(self, system, user, schema, **kwargs):
            from agents import schemas as sc

            out = super().ask(system, user, schema, **kwargs)
            if schema is sc.ScriptReview:
                issue = sc.Issue(section=2, problem="wrong statement", accuracy=True)
                return sc.ScriptReview(missing_concepts=[], issues=[issue])
            return out

    conn, video_id, out = run(Wrong(), tmp_path)
    assert out["problems"] == ["section 2: accuracy: wrong statement"]
    assert db.get_status(conn, video_id) is S.SCRIPTED


def test_fact_ids_never_reach_the_narration():
    from agents.specialists.writer_agent.agent import clean_narration

    text = "A neuron is a function (F1). It has a bias [F2, F8] and more (F12)."
    assert clean_narration(text) == "A neuron is a function. It has a bias and more."
    assert clean_narration("Press (F5 key) to reload.") == "Press (F5 key) to reload."


def test_rejected_section_triggers_one_targeted_search(tmp_path, monkeypatch):
    seen = []
    known = [{"url": u, "title": "t", "snippet": "s"} for u in ("https://a.org/1", "https://b.org/2")]
    extra = {"url": "https://c.org/3", "title": "Language models", "snippet": "language models"}

    def search(q, n):  # the extra page is offered only after the first research is saved
        later = (tmp_path / "facts.json").exists()
        return {"results": known + ([extra] if later else []), "errors": []}

    def read(url, n, start=0):
        seen.append(url)
        return QUOTE_B if "b.org" in url else QUOTE_A

    monkeypatch.setitem(registry.TOOLS, "web_search", search)
    monkeypatch.setitem(registry.TOOLS, "read_page", read)
    _, _, out = run(FakeRouter(["revise"]), tmp_path)
    assert "https://c.org/3" in (tmp_path / "facts.json").read_text()
    assert seen.count("https://c.org/3") == 1  # one search, for the rejected section only
    assert out["problems"] == []


def test_no_new_search_when_nothing_is_rejected(tmp_path):
    router = FakeRouter()
    run(router, tmp_path)
    assert router.calls.count("Query") == 0


def test_boosts_are_capped(tmp_path):
    router = FakeRouter(["revise"] * 50)
    run(router, tmp_path)
    assert router.calls.count("Query") <= 3


def test_boost_is_not_repeated_on_a_later_run(tmp_path, monkeypatch):
    extra = {"url": "https://c.org/3", "title": "Language models", "snippet": "language models"}
    known = [{"url": u, "title": "t", "snippet": "s"} for u in ("https://a.org/1", "https://b.org/2")]

    def search(q, n):
        later = (tmp_path / "facts.json").exists()
        return {"results": known + ([extra] if later else []), "errors": []}

    monkeypatch.setitem(registry.TOOLS, "web_search", search)
    monkeypatch.setitem(registry.TOOLS, "read_page",
                        lambda url, n, start=0: QUOTE_B if "b.org" in url else QUOTE_A)
    conn, video_id, _ = run(FakeRouter(["revise"]), tmp_path)
    assert (tmp_path / "boosted.json").exists()
    again = FakeRouter(["revise"])
    build_graph(again, conn).invoke(
        {"video_id": video_id, "topic": "How language models work", "folder": str(tmp_path),
         "problems": []})
    assert again.calls.count("Query") == 0


def test_irrelevant_pages_are_not_read(tmp_path, monkeypatch):
    seen = []
    off = {"url": "https://c.org/3", "title": "Japanese navy ships", "snippet": "language models"}
    known = [{"url": u, "title": "t", "snippet": "s"} for u in ("https://a.org/1", "https://b.org/2")]

    def search(q, n):
        later = (tmp_path / "facts.json").exists()
        return {"results": known + ([off] if later else []), "errors": []}

    monkeypatch.setitem(registry.TOOLS, "web_search", search)
    monkeypatch.setitem(registry.TOOLS, "read_page",
                        lambda url, n, start=0: seen.append(url) or QUOTE_A)
    run(FakeRouter(["revise"]), tmp_path)
    assert "https://c.org/3" not in seen


def test_sources_are_added_and_the_script_is_planned_again(tmp_path, monkeypatch):
    from orchestration.graph import add_sources

    run(FakeRouter(), tmp_path)
    before = (tmp_path / "facts.json").read_text().count('"id"')
    monkeypatch.setitem(registry.TOOLS, "read_page",
                        lambda url, n, start=0: QUOTE_A if start == 0 else "")
    added = add_sources(FakeRouter(), tmp_path, "How language models work", ["https://mine.org/1"])
    assert added > 0
    assert (tmp_path / "facts.json").read_text().count('"id"') == before + added
    assert not (tmp_path / "outline.json").exists()
    assert not list(tmp_path.glob("draft_*.json"))
    assert "https://mine.org/1" in (tmp_path / "sources.json").read_text()


def test_sources_before_research_are_kept_for_the_research_step(tmp_path):
    from orchestration.graph import add_sources

    assert add_sources(FakeRouter(), tmp_path, "t", ["https://mine.org/1"]) == 0
    assert "https://mine.org/1" in (tmp_path / "sources.json").read_text()


def test_model_reviewer_can_be_turned_off(tmp_path):
    class NoReview(FakeRouter):
        def ask(self, system, user, schema, **kw):
            assert schema.__name__ not in ("Review", "ScriptReview"), "the model reviewer ran"
            return super().ask(system, user, schema, **kw)

    router = NoReview()
    conn = db.connect(":memory:")
    video_id = db.add_topic(conn, "How language models work")
    out = build_graph(router, conn, 2, llm_review=False).invoke(
        {"video_id": video_id, "topic": "How language models work", "folder": str(tmp_path),
         "problems": []})
    assert "the model reviewer is OFF" in (tmp_path / "script.md").read_text()
    assert out["problems"] == []


def test_final_editor_receives_the_sourced_facts(tmp_path):
    class Spy(FakeRouter):
        seen = ""

        def ask(self, system, user, schema, **kw):
            if schema.__name__ == "ScriptReview":
                Spy.seen = user
            return super().ask(system, user, schema, **kw)

    run(Spy(), tmp_path)
    assert "<facts>" in Spy.seen and "predicts the next token" in Spy.seen


def test_short_section_is_a_warning_not_a_block(tmp_path):
    from agents import schemas as sc

    class Half(FakeRouter):
        def ask(self, system, user, schema, **kwargs):
            out = super().ask(system, user, schema, **kwargs)
            if schema is sc.Section:
                out.narration = "word. " * 100  # under the 130 word floor, impossible to cut up
            return out

    _, _, out = run(Half(), tmp_path)
    # the whole script is short too, and that one still stops the video (a 3 minute video)
    assert out["problems"] == ["script is 600 words, need 870 to 1370"]
    document = (tmp_path / "script.md").read_text()
    assert "WARNING: section 1: length is 100 words" in document
    assert "UNRESOLVED: section 1: length" not in document
