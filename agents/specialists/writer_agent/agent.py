"""Plans and writes the script from verified facts only. Has no tools."""

import re

from agents.schemas import Outline, Section, VisualPlan
from prompts.library import prompts

FACT_REF = re.compile(r"\s*[(\[]\s*F\d+(?:\s*[,;]\s*F\d+)*\s*[)\]]")


def clean_narration(text: str) -> str:
    """Remove fact ids such as (F3): the voice would read them aloud."""
    return FACT_REF.sub("", text)


BAD_OPENERS = ("in this video", "welcome", "hello", "hi ", "hey", "today", "have you ever wondered",
               "ever wondered", "let's", "let us", "so ", "this video", "in today")
MAX_OPENING_WORDS = 22


def weak_opening(narration: str) -> str:
    """Why the first sentence is a weak hook, or an empty string."""
    first = re.split(r"(?<=[.!?])\s+", narration.strip(), maxsplit=1)[0]
    if first.lower().startswith(BAD_OPENERS):
        return "the first sentence is a greeting or a stock opener"
    if len(first.split()) > MAX_OPENING_WORDS:
        return f"the first sentence is too long ({len(first.split())} words, at most 15 is best)"
    return ""


def format_facts(facts: list[dict], with_quotes: bool) -> str:
    return "\n".join(
        f"{f['id']}: {f['fact']}" + (f' | quote: "{f["quote"]}"' if with_quotes else "")
        for f in facts
    )


def plan(router, topic: str, facts: list[dict], concepts: list[dict]) -> Outline:
    names = "; ".join(c["name"] for c in concepts)
    user = (
        f"<topic>{topic}</topic>\nConcepts to explain: {names}\n"
        f"<facts>\n{format_facts(facts, False)}\n</facts>"
    )
    outline = router.ask(prompts.OUTLINE, user, Outline, max_tokens=2000)
    outline.sections = outline.sections[:6]
    used: set[str] = set()
    for section in outline.sections:  # one fact, one section
        section.fact_ids = [i for i in dict.fromkeys(section.fact_ids) if i not in used]
        used.update(section.fact_ids)
    return outline


def write_section(router, title: str, planned: dict, facts: list[dict],
                  draft: str = "", problems: list[str] | None = None,
                  others: str = "", opening: bool = False) -> Section:
    user = (
        f"<topic>{title}</topic>\nSection: {planned['heading']}. Goal: {planned['goal']}\n"
        f"Other sections (do not cover them): {others}\n"
        f"<facts>\n{format_facts(facts, True)}\n</facts>"
    )
    if problems:
        user += f"\n<draft>\n{draft}\n</draft>\nFix these problems: " + "; ".join(problems)[:1200]
    if opening:
        user += "\n" + prompts.HOOK
    section = router.ask(prompts.WRITE, user, Section, max_tokens=2200)
    section.narration = clean_narration(section.narration)
    reason = weak_opening(section.narration) if opening else ""
    if reason:  # one more try, never a block: the facts-based checks decide what is accepted
        retry = user + f"\n<draft>\n{section.narration}\n</draft>\nFix this only: {reason}."
        again = router.ask(prompts.WRITE, retry, Section, max_tokens=2200)
        again.narration = clean_narration(again.narration)
        if not weak_opening(again.narration):
            return again
    return section


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _grounded(label: str, spoken: set[str]) -> bool:
    """A slide label may not bring in numbers or ideas the narration never says."""
    words = _words(label)
    if not words or any(w.isdigit() and w not in spoken for w in words):
        return False
    return sum(w in spoken or w.rstrip("s") in spoken for w in words) * 2 >= len(words)


def plan_visuals(router, heading: str, lines: list[str]) -> list[dict]:
    numbered = "\n".join(f"{n}. {line}" for n, line in enumerate(lines, 1))
    answer = router.ask(prompts.VISUALS, f"<topic>{heading}</topic>\n<draft>\n{numbered}\n</draft>",
                        VisualPlan, max_tokens=1500)
    spoken = set(_words(" ".join(lines)))
    spoken |= {w.rstrip("s") for w in spoken}
    scenes: dict[int, dict] = {}
    for scene in sorted(answer.scenes, key=lambda s: s.start):
        items = [i.strip() for i in scene.items if len(i) <= 32 and _grounded(i, spoken)][:4]
        title = scene.title.strip()[:60]
        if not _grounded(title, spoken):
            title = heading
        kind = scene.kind
        if kind == "compare" and len(items) != 2:
            kind = "list"
        if kind == "statement" or len(items) < 2:
            kind, items = "statement", []
        start = min(max(scene.start, 1), len(lines))
        scenes[start] = {"start": start, "kind": kind, "title": title, "items": items}
    ordered = [scenes[k] for k in sorted(scenes)]
    if not ordered:
        return [{"start": 1, "kind": "statement", "title": heading, "items": []}]
    ordered[0]["start"] = 1
    return ordered
