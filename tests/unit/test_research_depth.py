import pytest

from agents import schemas as sc
from agents.specialists.research_agent import agent as research_agent
from tools import registry
from tools.definitions.http import ToolError

TEXT = "Spring tides happen when the Sun, Earth and Moon line up in a row."


class Router:
    """Picks the pages, then returns one verified fact per page part it is shown."""

    def __init__(self):
        self.reads = 0

    def ask(self, prompt, user, schema, **kwargs):
        if schema is sc.Picks:
            return sc.Picks(urls=["https://en.wikipedia.org/wiki/Tide"])
        self.reads += 1
        return sc.Extraction(facts=[sc.ExtractedFact(fact="f", quote=TEXT) for _ in range(4)])


def tools(monkeypatch, parts):
    """`parts` = how many 6000-character windows the page has."""
    calls = []
    results = [{"url": "https://en.wikipedia.org/wiki/Tide", "title": "t", "snippet": "s"},
               {"url": "https://en.wikipedia.org/wiki/Tidal_force", "title": "t", "snippet": "s"}]
    monkeypatch.setitem(registry.TOOLS, "web_search",
                        lambda q, n: {"results": results, "errors": []})

    def read(url, n, start=0):
        calls.append((url, start))
        body = TEXT if start // 6000 < parts else ""
        return f'<web_data source="{url}">\n{body}\n</web_data>'

    monkeypatch.setitem(registry.TOOLS, "read_page", read)
    return calls


CONCEPTS = [{"name": "tides", "query": "tides"}]


def test_second_part_of_a_page_is_read_when_facts_are_short(monkeypatch):
    calls = tools(monkeypatch, parts=2)
    facts = research_agent.research(Router(), "tides", CONCEPTS)
    assert len(facts) >= research_agent.TARGET_FACTS
    assert any(start == 6000 for _, start in calls)


def test_no_second_read_when_the_first_is_enough(monkeypatch):
    calls = tools(monkeypatch, parts=1)
    monkeypatch.setattr(research_agent, "TARGET_FACTS", 4)
    monkeypatch.setattr(research_agent, "MIN_FACTS", 4)
    research_agent.research(Router(), "tides", CONCEPTS)
    assert all(start == 0 for _, start in calls)


def test_stops_before_writing_when_facts_are_too_few(monkeypatch):
    tools(monkeypatch, parts=1)
    monkeypatch.setattr(research_agent, "MIN_FACTS", 99)
    with pytest.raises(ToolError, match="stopped before writing"):
        research_agent.research(Router(), "tides", CONCEPTS)


def test_wrap_untrusted_can_start_later_in_the_text():
    from governance.guardrails.safety import wrap_untrusted
    text = "First part. " * 10 + "Second part here."
    assert "Second part here." in wrap_untrusted(text, "https://a.org", 50, start=120)
    assert "First part" not in wrap_untrusted(text, "https://a.org", 50, start=120)


def fact(text):
    return {"id": "F1", "fact": text, "quote": text, "url": "u"}


def test_weak_concept_is_found_by_keywords_not_in_the_topic():
    topic = "What happens when a deep-sea internet cable is cut and how repairs are done"
    concepts = [{"name": "Cable repair ship", "query": "cable repair ship"},
                {"name": "Fibre light signal", "query": "fiber light signal"}]
    facts = [fact("Light signals travel in the fibre."), fact("Fibre carries light signal data."),
             fact("A repair ship lifts the cable.")]
    weak = research_agent.weak_concepts(facts, concepts, topic)
    assert [c["name"] for c in weak] == ["Cable repair ship"]


def test_weak_concept_is_searched_again_and_its_facts_added(monkeypatch):
    searched, read = [], []
    results = [{"url": "https://en.wikipedia.org/wiki/Tide", "title": "t", "snippet": "s"}]

    def search(q, n):
        searched.append(q)
        extra = [{"url": "https://example.org/ships", "title": "t", "snippet": "s"}]
        return {"results": results if len(searched) == 1 else extra, "errors": []}

    def reader(url, n, start=0):
        read.append(url)
        return f'<web_data source="{url}">\n{TEXT}\n</web_data>'

    monkeypatch.setitem(registry.TOOLS, "web_search", search)
    monkeypatch.setitem(registry.TOOLS, "read_page", reader)
    monkeypatch.setattr(research_agent, "weak_concepts",
                        lambda f, c, t: c if "https://example.org/ships" not in read else [])
    research_agent.research(Router(), "tides", [{"name": "ships", "query": "ships"}])
    assert "https://example.org/ships" in read
    assert searched == ["ships", "ships"]


def test_sources_from_the_person_are_read_and_verified(monkeypatch):
    calls = []

    def read(url, n, start=0):
        calls.append(url)
        body = TEXT if start == 0 else ""
        return f'<web_data source="{url}">\n{body}\n</web_data>'

    monkeypatch.setitem(registry.TOOLS, "read_page", read)
    known = [{"id": "F1", "fact": "f", "quote": TEXT, "url": "https://old.org"}]
    new = research_agent.read_sources(
        Router(), "tides", ["https://mine.org/a", "https://old.org", "https://mine.org/a"], known)
    assert {f["url"] for f in new} == {"https://mine.org/a"}
    assert new[0]["id"] == "F2" and len(new) == 4
    assert "https://old.org" not in calls  # already used: not read again


def test_unreadable_link_is_skipped_not_fatal(monkeypatch, capsys):
    def read(url, n, start=0):
        raise ToolError("unsafe URL refused")

    monkeypatch.setitem(registry.TOOLS, "read_page", read)
    assert research_agent.read_sources(Router(), "t", ["http://127.0.0.1/x"], []) == []
    assert "Lien ignoré" in capsys.readouterr().out


def test_failure_message_names_the_missing_concepts_and_the_sources_option(monkeypatch):
    tools(monkeypatch, parts=1)
    monkeypatch.setattr(research_agent, "MIN_FACTS", 99)
    concepts = [{"name": "Repair vessels", "query": "repair vessels"}]
    with pytest.raises(ToolError) as error:
        research_agent.research(Router(), "tides", concepts)
    assert "--sources" in str(error.value) and "Repair vessels" in str(error.value)
