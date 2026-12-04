"""Plans and writes the script from verified facts only. Has no tools."""

import re

from agents.schemas import Outline, Section, VisualPlan
from prompts.library import prompts

FACT_REF = re.compile(r"\s*[(\[]\s*F\d+(?:\s*[,;]\s*F\d+)*\s*[)\]]")


def clean_narration(text: str) -> str:
    """Remove fact ids such as (F3): the voice would read them aloud."""
    return FACT_REF.sub("", text)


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
                  others: str = "") -> Section:
    user = (
        f"<topic>{title}</topic>\nSection: {planned['heading']}. Goal: {planned['goal']}\n"
        f"Other sections (do not cover them): {others}\n"
        f"<facts>\n{format_facts(facts, True)}\n</facts>"
    )
    if problems:
        user += f"\n<draft>\n{draft}\n</draft>\nFix these problems: " + "; ".join(problems)[:1200]
    section = router.ask(prompts.WRITE, user, Section, max_tokens=2200)
    section.narration = clean_narration(section.narration)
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
