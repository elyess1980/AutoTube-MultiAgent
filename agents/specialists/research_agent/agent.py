"""Finds sources and extracts facts. Code runs the tools; the model only chooses and extracts."""

import logging
import re
import unicodedata

from agents.schemas import (
    Concepts,
    Extraction,
    Picks,
    Query,
    RatedTopics,
    TopicIdeas,
    TrendingIdeas,
)
from prompts.library import prompts
from tools.definitions.http import ToolError, fetch
from tools.definitions.reader_tool import _wikipedia_text
from tools.definitions.search_tool import search_wikipedia
from tools.registry import get_tools

log = logging.getLogger("research")
MAX_PAGES = 6
MAX_EXTRA_PAGES = 4  # read more only when the chosen pages were not enough
MIN_FACTS = 8  # below this the script cannot be written without unsupported claims
TARGET_FACTS = 12  # keep reading while below this
FACTS_PER_PAGE = 4
WINDOW = 6000  # characters read per model call
WINDOWS = 2  # a page is read in up to two windows; the second only when facts are short
MIN_PER_CONCEPT = 2  # facts every concept needs before writing starts
MAX_WEAK_SEARCHES = 2  # concepts searched again, and pages read for each
MIN_COVERAGE = 9000  # characters of the best Wikipedia page: a guess, tuned from real runs
THIN_PENALTY = 10  # a topic Wikipedia covers thinly sinks below every usable topic
FILLER = {"the", "a", "an", "and", "of", "to", "in", "on", "for", "why", "how", "what", "they",
          "it", "is", "are", "work", "works", "working", "behind", "engineering", "inside",
          "science", "physics", "explained", "really", "actually", "does", "do", "you", "your",
          "that", "this", "with", "about", "secret", "secrets", "hidden", "truth", "weird"}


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


DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2212"), "-")


def clean_topic(text: str) -> str:
    """Plain ASCII-friendly text: special hyphens, odd spaces and invisible characters removed."""
    text = unicodedata.normalize("NFKC", text.translate(DASHES))
    text = "".join(c for c in text if c.isprintable())
    return " ".join(text.split())


def suggest_trending(router) -> list[str]:
    """Topics from what people read now (technology and science headlines, Hacker News).

    The news is only a hint: each proposal is a timeless explainer that must name the listed
    signal it comes from; a proposal without a real signal is dropped."""
    tools = get_tools("research_agent")
    signals: dict[str, str] = {}
    for label, name, count in (("News headlines", "get_news_headlines", 20),
                               ("Hacker News", "get_trending_topics", 15)):
        try:
            titles = [clean_topic(row["title"]) for row in tools[name](count)]
        except (ToolError, ValueError, KeyError) as exc:
            print(f"{label}: unavailable ({exc})")
            continue
        print(f"{label} (latest):")
        for title in titles[:10]:
            print(f"  {title}")
        for title in titles:
            signals.setdefault(title.casefold(), title)
    if not signals:
        raise ToolError("no trending source could be read; try without --trending")
    listing = "\n".join(t.replace("<", " ").replace(">", " ") for t in signals.values())
    answer = router.ask(prompts.TRENDING, f"<results>\n{listing}\n</results>", TrendingIdeas)
    topics = []
    for idea in answer.ideas:
        if clean_topic(idea.signal).casefold() in signals:
            topics.append(clean_topic(idea.topic))
        else:
            log.info("trending idea dropped: its signal is not in the list")
    print("Proposed explainer topics:")
    return topics


def wiki_coverage(topic: str, fetcher=fetch) -> int:
    """Characters in the longest of the two best Wikipedia matches; -1 when unknown.

    Code only, no model. Facts must come from sources, so a topic with no deep page fails."""
    words = [w for w in re.findall(r"[A-Za-z0-9']+", topic) if w.casefold() not in FILLER]
    try:
        hits = search_wikipedia(" ".join(words[:5]), 2, fetcher)
        return max((len(_wikipedia_text(h["url"], fetcher)) for h in hits), default=0)
    except (ToolError, ValueError, KeyError):
        return -1


def rate_topics(router, topics: list[str], coverage=None) -> list[dict]:
    """Add advice to each topic, best first. An unrated topic is kept at the end.

    coverage: optional function topic -> Wikipedia characters; thin topics are pushed down."""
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
        chars = coverage(topic) if coverage else -1
        thin = 0 <= chars < MIN_COVERAGE
        rated.append({"topic": topic,
                      "score": 2 * visuals - penalty[item.difficulty] - (THIN_PENALTY if thin else 0),
                      "french": item.french, "difficulty": item.difficulty,
                      "visuals": visuals, "reason": item.reason, "wiki": chars})
    return sorted(rated, key=lambda r: -r["score"])


def essential_concepts(router, topic: str) -> list[dict]:
    answer = router.ask(prompts.CONCEPTS, f"<topic>{topic}</topic>", Concepts)
    return [c.model_dump() for c in answer.concepts[:5]]


def _enough(facts: list[dict]) -> bool:
    return len(facts) >= TARGET_FACTS and len({f["url"] for f in facts}) >= 2


def _words(text: str) -> set[str]:
    return {w.casefold() for w in re.findall(r"[A-Za-z]{4,}", text)} - FILLER


def weak_concepts(facts: list[dict], concepts: list[dict], topic: str) -> list[dict]:
    """Concepts with fewer than MIN_PER_CONCEPT facts. Code only: keyword match on 5-letter stems.

    Words of the topic itself are ignored (they match every fact), unless nothing else is left."""
    stems = [_flat(f["fact"] + " " + f["quote"]) for f in facts]
    weak = []
    for concept in concepts:
        words = _words(concept["name"] + " " + concept["query"])
        specific = {w for w in words if w[:5] not in {t[:5] for t in _words(topic)}} or words
        keys = {w[:5] for w in specific}
        hits = sum(1 for text in stems if any(k in text for k in keys))
        if hits < MIN_PER_CONCEPT:
            weak.append(concept)
    return weak


def relevant(result: dict, topic: str, query: str) -> bool:
    """A page worth reading for a rejected section: its title shares a word with the topic and
    title plus snippet share two words with the query. Rough, on purpose strict: a missed page
    only means the section is rejected as before; a wrong page wastes tokens."""
    def stems(text: str) -> set[str]:
        return {w[:5] for w in _words(text)}

    title = stems(result["title"])
    both = title | stems(result.get("snippet", ""))
    return bool(title & stems(topic)) and len(both & stems(query)) >= min(2, len(stems(query)))


def read_sources(router, topic: str, urls: list[str], facts: list[dict]) -> list[dict]:
    """Facts from links chosen by the person. Same rules as any page: the quote must be on the page.

    Pages already used are skipped; an unreadable or unsafe link is reported and skipped."""
    tools = get_tools("research_agent")
    tag = f"<topic>{topic}</topic>"
    known = {f["url"] for f in facts}
    found: list[dict] = []
    for url in dict.fromkeys(urls):
        if url in known:
            continue
        for window in range(WINDOWS):
            try:
                page = tools["read_page"](url, WINDOW, start=window * WINDOW)
            except ToolError as exc:
                print(f"Lien ignoré ({exc}): {url}")
                break
            if window and not _body(page):
                break
            for item in router.ask(prompts.EXTRACT, f"{tag}\n{page}",
                                   Extraction).facts[:FACTS_PER_PAGE]:
                if len(item.quote) >= 20 and _flat(item.quote) in _flat(page):
                    found.append({"id": f"F{len(facts) + len(found) + 1}", "fact": item.fact,
                                  "quote": item.quote[:400], "url": url})
        log.info("your source %s: %d facts so far", url, len(found))
    return found


def research_more(router, topic: str, heading: str, known: set[str], first_id: int) -> list[dict]:
    """New facts for ONE section whose claims were rejected. Searches the section directly and
    reads up to MAX_WEAK_SEARCHES pages not read before. Returns [] when nothing useful is found."""
    tools = get_tools("research_agent")
    focus = f"<topic>{topic}</topic>\n<topic>Section: {heading}</topic>"
    query = router.ask(prompts.FOCUS, focus, Query).query.strip()[:80]
    if not query:
        return []
    try:
        results = tools["web_search"](query, 6)["results"]
    except ToolError as exc:
        log.warning("search: %s", exc)
        return []
    found: list[dict] = []
    fresh = [r for r in results if r["url"] not in known and relevant(r, topic, query)]
    for url in [r["url"] for r in fresh][:MAX_WEAK_SEARCHES]:
        try:
            page = tools["read_page"](url, WINDOW)
        except ToolError as exc:
            log.warning("skipped %s: %s", url, exc)
            continue
        for item in router.ask(prompts.EXTRACT, f"{focus}\n{page}",
                               Extraction).facts[:FACTS_PER_PAGE]:
            if len(item.quote) >= 20 and _flat(item.quote) in _flat(page):
                found.append({"id": f"F{first_id + len(found)}", "fact": item.fact,
                              "quote": item.quote[:400], "url": url})
        log.info("research: %s for '%s': %d new facts so far", url, query, len(found))
    return found


def _body(page: str) -> str:
    """The text inside the <web_data> wrapper."""
    return page.split("\n", 1)[-1].rsplit("\n</web_data>", 1)[0].strip()


def research(router, topic: str, concepts: list[dict], extra_urls: list[str] | None = None
             ) -> list[dict]:
    """Return facts: {id, fact, quote, url}. Only quotes found on the page are kept.

    extra_urls: links given by the person, read first."""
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
    facts: list[dict] = read_sources(router, topic, extra_urls or [], [])
    chosen = [u for u in dict.fromkeys(picks) if u in found][:MAX_PAGES]
    spare = [u for u in found if u.startswith("https://en.wikipedia.org/") and u not in chosen]
    sources = chosen + spare[:MAX_EXTRA_PAGES]
    dead: set[str] = set()

    def add_facts(url: str, page: str, focus: str, part: int) -> None:
        extracted = router.ask(prompts.EXTRACT, f"{focus}\n{page}",
                               Extraction).facts[:FACTS_PER_PAGE]
        for item in extracted:
            if len(item.quote) >= 20 and _flat(item.quote) in _flat(page):
                facts.append({"id": f"F{len(facts) + 1}", "fact": item.fact,
                              "quote": item.quote[:400], "url": url})
        log.info("%s (part %d): %d facts so far", url, part, len(facts))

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
            add_facts(url, page, tag, window + 1)
    read = set(sources)
    for concept in weak_concepts(facts, concepts, topic)[:MAX_WEAK_SEARCHES]:
        log.info("research: few facts about '%s'; searching it directly", concept["name"])
        try:
            results = tools["web_search"](concept["query"], 5)["results"]
        except ToolError as exc:
            log.warning("search: %s", exc)
            continue
        extra = [r["url"] for r in results if r["url"] not in read][:MAX_WEAK_SEARCHES]
        for url in extra:
            read.add(url)
            try:
                page = tools["read_page"](url, WINDOW)
            except ToolError as exc:
                log.warning("skipped %s: %s", url, exc)
                continue
            focus = f"<topic>{topic}</topic>\n<topic>Concepts to cover: {concept['name']}</topic>"
            add_facts(url, page, focus, 1)
    if len(facts) < MIN_FACTS or len({f["url"] for f in facts}) < 2:
        missing = "; ".join(c["name"] for c in weak_concepts(facts, concepts, topic))
        raise ToolError(f"not enough verified facts ({len(facts)}, need {MIN_FACTS}); stopped before"
                        " writing to save tokens. Try another topic, or add your own links with"
                        " --sources" + (f". Little or nothing found about: {missing}" if missing else ""))
    return facts[:24]
