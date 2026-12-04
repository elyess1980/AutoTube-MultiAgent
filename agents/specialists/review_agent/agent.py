"""Checks one section: first with code, then with the model."""

import re

from agents.schemas import Review, ScriptReview, Section
from agents.specialists.writer_agent.agent import format_facts
from governance.guardrails.safety import check_claims
from prompts.library import prompts

MIN_WORDS, MAX_WORDS = 130, 240  # per section, a loose guard
MIN_TOTAL, MAX_TOTAL = 870, 1370  # whole script: about 5 to 8 minutes at 172 words/min


def numbers(text: str) -> set[str]:
    found = (n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", text))
    return {n for n in found if len(n) > 1}


def code_checks(section: Section, facts: list[dict]) -> list[str]:
    """Deterministic checks that need no model."""
    problems = []
    words = len(section.narration.split())
    if not MIN_WORDS <= words <= MAX_WORDS:
        problems.append(f"length is {words} words, need {MIN_WORDS} to {MAX_WORDS}")
    by_id = {f["id"]: f for f in facts}
    if section.claims:
        claims = [{"text": c.text,
                   "sources": [by_id[i]["url"] if i in by_id else f"unknown:{i}"
                               for i in c.fact_ids]} for c in section.claims]
        problems += check_claims(claims, {f["url"] for f in facts})
    known = numbers(" ".join(f["quote"] for f in facts))
    for number in sorted(numbers(section.narration) - known):
        problems.append(f"number {number} is not in any source quote")
    return problems


def review(router, section: Section, facts: list[dict]) -> list[str]:
    problems = code_checks(section, facts)
    if problems:
        return problems
    claims = "\n".join(f"- {c.text} {c.fact_ids}" for c in section.claims)
    user = (
        f"<facts>\n{format_facts(facts, True)}\n</facts>\n"
        f"<draft>\n{section.narration}\n\nListed claims:\n{claims}\n</draft>"
    )
    result = router.ask(prompts.REVIEW, user, Review, max_tokens=2200, effort="medium")
    if result.verdict == "pass":
        return []
    return result.problems or ["reviewer asked for a revision without details"]


def repeated_sentences(narrations: list[str]) -> list[tuple[int, str]]:
    """Same long sentence in two sections: (section number, problem)."""
    seen: dict[str, int] = {}
    problems = []
    for number, narration in enumerate(narrations, 1):
        for sentence in re.split(r"(?<=[.!?])\s+", narration):
            key = " ".join(re.findall(r"[a-z0-9]+", sentence.lower()))
            if len(key.split()) < 8:
                continue
            if seen.setdefault(key, number) != number:
                problems.append((number, f"repeats a sentence of section {seen[key]}"))
    return problems


def review_script(router, title: str, sections: list[Section],
                  concepts: list[dict]) -> list[tuple[int, str]]:
    """Whole-script review. Section 0 means the script as a whole."""
    found = repeated_sentences([s.narration for s in sections])
    names = "; ".join(c["name"] for c in concepts)
    body = "\n\n".join(f"[Section {n}] {s.narration}" for n, s in enumerate(sections, 1))
    user = f"<topic>{title}</topic>\nConcepts: {names}\n<draft>\n{body}\n</draft>"
    result = router.ask(prompts.FINAL_REVIEW, user, ScriptReview, max_tokens=2500, effort="medium")
    found += [(i.section if 1 <= i.section <= len(sections) else 0, i.problem)
              for i in result.issues]
    found += [(0, f"concept not explained: {c}") for c in result.missing_concepts]
    return found
