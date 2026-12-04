"""Plans and writes the script from verified facts only. Has no tools."""

import re

from agents.schemas import Outline, Section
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
