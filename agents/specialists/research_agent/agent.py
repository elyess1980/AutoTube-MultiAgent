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
MIN_FACTS = 8  # below this the script cannot be written without unsupported claims
TARGET_FACTS = 12  # keep reading while below this
FACTS_PER_PAGE = 4
WINDOW = 6000  # characters read per model call
WINDOWS = 2  # a page is read in up to two windows; the second only when facts are short


def _flat(text: str) -> str:
    return " ".join(re.sub(r"\[\d+\]", "", text).split()).casefold()


def suggest_topics(router, wide: bool = False) -> list[str]:
    """Show the signals used, then propose topics. Falls back to Hacker News.

    wide: the most viewed Science & Technology and Education videos instead of a phrase search."""
    tools = get_tools("research_agent")
    try:
        videos = tools["get_youtube_trends_wide" if wide else "get_youtube_trends"](
            20 if wide else 15)
        if not videos:
            raise ToolError("YouTube returned no videos")
        print("Popular on YouTube (last 7 days):")
        for video in videos[:15 if wide else 10]:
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
    return len(facts) >= TARGET_FACTS and len({f["url"] for f in facts}) >= 2


def _body(page: str) -> str:
    """The text inside the <web_data> wrapper."""
    return page.split("\n", 1)[-1].rsplit("\n</web_data>", 1)[0].strip()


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
    sources = chosen + spare[:MAX_EXTRA_PAGES]
    dead: set[str] = set()
    for window in range(WINDOWS):
        for position, url in enumerate(sources):
            if url in dead or ((window or position >= len(chosen)) and _enough(facts)):
                continue
            try:
                page = tools["read_page"](url, WINDOW, start=window * WINDOW)
            except ToolError as exc:
                log.warning("skipped %s: %s", url, exc)
                dead.add(url)
                continue
            if window and not _body(page):
                continue  # the page has no more text
            extracted = router.ask(prompts.EXTRACT, f"{tag}\n{page}",
                                   Extraction).facts[:FACTS_PER_PAGE]
            for item in extracted:
                if len(item.quote) >= 20 and _flat(item.quote) in _flat(page):
                    facts.append({"id": f"F{len(facts) + 1}", "fact": item.fact,
                                  "quote": item.quote[:400], "url": url})
            log.info("%s (part %d): %d facts so far", url, window + 1, len(facts))
    if len(facts) < MIN_FACTS or len({f["url"] for f in facts}) < 2:
        raise ToolError(f"not enough verified facts ({len(facts)}, need {MIN_FACTS}); "
                        "stopped before writing to save tokens. Try another topic")
    return facts[:24]
