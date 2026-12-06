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
