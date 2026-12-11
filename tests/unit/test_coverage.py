import json

from agents import schemas as sc
from agents.specialists.research_agent import agent
from orchestration.guided import show_topics
from tools.definitions.http import ToolError


def wikipedia(sizes):
    """A fake Wikipedia: search returns the titles in `sizes`, each page has that many characters."""
    def fetch(url):
        if "list=search" in url:
            hits = [{"title": t, "snippet": ""} for t in sizes]
            return json.dumps({"query": {"search": hits}}).encode(), "application/json"
        title = url.split("titles=")[1].split("&")[0].replace("_", " ")
        text = {"extract": "word " * (sizes[title] // 5)}
        return json.dumps({"query": {"pages": {"1": text}}}).encode(), "application/json"
    return fetch


def test_coverage_is_the_longest_of_the_best_two_pages():
    chars = agent.wiki_coverage("Why runaway truck ramps work", wikipedia({"Ramp": 4000, "Truck": 12000}))
    assert 11000 < chars <= 12000


def test_coverage_is_unknown_when_wikipedia_fails():
    def broken(url):
        raise ToolError("down")
    assert agent.wiki_coverage("anything", broken) == -1


def test_filler_words_are_not_searched():
    seen = []

    def fetch(url):
        seen.append(url)
        return json.dumps({"query": {"search": []}}).encode(), "application/json"
    agent.wiki_coverage("The engineering behind runaway truck ramps and why they work", fetch)
    assert "runaway+truck+ramps" in seen[0]


def test_thin_topics_sink_and_are_marked():
    class Router:
        def ask(self, *a, **k):
            rate = lambda n: sc.RatedTopic(number=n, french="f", difficulty="facile",
                                           visuals=5, reason="r")
            return sc.RatedTopics(topics=[rate(1), rate(2), rate(3)])

    size = {"Thin": 3000, "Deep": 20000}
    rated = agent.rate_topics(Router(), ["Thin", "Deep", "Unknown"], lambda t: size.get(t, -1))
    assert [r["topic"] for r in rated] == ["Deep", "Unknown", "Thin"]
    assert rated[-1]["score"] <= 0 < rated[0]["score"]
    lines = []
    show_topics(rated, lines.append)
    assert any("ATTENTION" in line for line in lines)
    assert sum("ATTENTION" in line for line in lines) == 1
