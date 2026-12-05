"""Finds sources and extracts facts. Code runs the tools; the model only chooses and extracts."""

import logging
import re

from agents.schemas import Concepts, Extraction, Picks, RatedTopics, TopicIdeas
from prompts.library import prompts
from tools.definitions.http import ToolError
from tools.registry import get_tools

log = logging.getLogger("research")
MAX_PAGES = 6
MAX_EXTRA_PAGES = 4  # read more only when the chosen pages were not enough
MIN_FACTS = 6
FACTS_PER_PAGE = 4


def _flat(text: str) -> str:
    return " ".join(re.sub(r"\[\d+\]", "", text).split()).casefold()


def suggest_topics(router) -> list[str]:
    """Show the signals used, then propose original topics. Falls back to Hacker News."""
    tools = get_tools("research_agent")
    try:
        videos = tools["get_youtube_trends"](15)
        if not videos:
            raise ToolError("YouTube returned no videos")
        print("Popular on YouTube (last 7 days):")
        for video in videos[:10]:
            print(f"  {video['views']:>10,} views | {video['title']}")
        titles = [v["title"] for v in videos]
    except ToolError as exc:
        print(f"YouTube trends unavailable ({exc}). Using Hacker News instead.")
        titles = [s["title"] for s in tools["get_trending_topics"](20)]
    listing = "\n".join(t.replace("<", " ").replace(">", " ") for t in titles)
    print("Proposed original topics:")
    return router.ask(prompts.IDEAS, f"<results>\n{listing}\n</results>", TopicIdeas).topics


def rate_topics(router, topics: list[str]) -> list[dict]:
    """Add advice to each topic, best first. An unrated topic is kept at the end."""
    listing = "\n".join(f"{n}. {t}" for n, t in enumerate(topics, 1))
    answer = router.ask(prompts.RATE, f"<topic>{listing}</topic>", RatedTopics, max_tokens=1800)
    advice = {r.number: r for r in answer.topics}
    penalty = {"facile": 0, "moyen": 2, "difficile": 5}
    rated = []
    for number, topic in enumerate(topics, 1):
        item = advice.get(number)
        if item is None:
            rated.append({"topic": topic, "score": -99, "french": "", "difficulty": "?",
                          "visuals": 0, "reason": "pas d'avis"})
            continue
        visuals = min(max(item.visuals, 1), 5)
        rated.append({"topic": topic, "score": 2 * visuals - penalty[item.difficulty],
                      "french": item.french, "difficulty": item.difficulty,
                      "visuals": visuals, "reason": item.reason})
    return sorted(rated, key=lambda r: -r["score"])


def essential_concepts(router, topic: str) -> list[dict]:
    answer = router.ask(prompts.CONCEPTS, f"<topic>{topic}</topic>", Concepts)
    return [c.model_dump() for c in answer.concepts[:5]]


def _enough(facts: list[dict]) -> bool:
    return len(facts) >= MIN_FACTS and len({f["url"] for f in facts}) >= 2


def research(router, topic: str, concepts: list[dict]) -> list[dict]:
    """Return facts: {id, fact, quote, url}. Only quotes found on the page are kept."""
    tools = get_tools("research_agent")
    tag = f"<topic>{topic}</topic>"
    names = "; ".join(c["name"] for c in concepts)
    tag += f"\n<topic>Concepts to cover: {names}</topic>"
    queries = [c["query"] for c in concepts]
    found: dict[str, dict] = {}
    for query in queries:
        out = tools["web_search"](query, 4)
        for error in out["errors"]:
            log.warning("search: %s", error)
        for item in out["results"][:9]:
            found.setdefault(item["url"], item)
    if not found:
        raise ToolError("no search results")
    listing = "\n".join(
        f"- {r['url']} | {r['title']} | {r['snippet'][:100]}" for r in list(found.values())[:30]
    )
    picks = router.ask(prompts.PICK, f"{tag}\n<results>\n{listing}\n</results>", Picks).urls
    facts: list[dict] = []
    chosen = [u for u in dict.fromkeys(picks) if u in found][:MAX_PAGES]
    spare = [u for u in found if u.startswith("https://en.wikipedia.org/") and u not in chosen]
    for position, url in enumerate(chosen + spare[:MAX_EXTRA_PAGES]):
        if position >= len(chosen) and _enough(facts):
            break
        try:
            page = tools["read_page"](url, 6000)
        except ToolError as exc:
            log.warning("skipped %s: %s", url, exc)
            continue
        extracted = router.ask(prompts.EXTRACT, f"{tag}\n{page}", Extraction).facts[:FACTS_PER_PAGE]
        for item in extracted:
            if len(item.quote) >= 20 and _flat(item.quote) in _flat(page):
                facts.append({"id": f"F{len(facts) + 1}", "fact": item.fact,
                              "quote": item.quote[:400], "url": url})
        log.info("%s: %d facts so far", url, len(facts))
    if not _enough(facts):
        raise ToolError(f"not enough verified facts ({len(facts)}); try a different topic wording")
    return facts[:24]
