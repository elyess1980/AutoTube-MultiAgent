"""Checks one section: first with code, then with the model."""

import re

from agents.schemas import Fixes, Review, ScriptReview, Section
from agents.specialists.writer_agent.agent import format_facts
from governance.guardrails.safety import check_claims
from prompts.library import prompts

MIN_WORDS, MAX_WORDS = 130, 240  # per section, a loose guard
THIN_FACTS = 3  # a section with fewer sourced facts may be shorter than MIN_WORDS
THIN_TOTAL = 600  # lowest accepted script when sections are short because facts are few
MIN_TOTAL, MAX_TOTAL = 870, 1370  # whole script: about 5 to 8 minutes at 172 words/min
LENGTH_TOLERANCE = 0.9  # a section up to 10% under its floor is accepted (128 words vs 130)
MAX_CUT_SHARE = 0.35  # never delete more than this share of a section


def section_floor(fact_count: int) -> int:
    """Shortest accepted section. Few facts means a shorter section, never invented filler."""
    return MIN_WORDS if fact_count >= THIN_FACTS else max(60, 40 * fact_count + 20)


def numbers(text: str) -> set[str]:
    found = (n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", text))
    return {n for n in found if len(n) > 1}


def code_checks(section: Section, facts: list[dict]) -> list[str]:
    """Deterministic checks that need no model."""
    problems = []
    words = len(section.narration.split())
    floor = section_floor(len(facts))
    if not floor * LENGTH_TOLERANCE <= words <= MAX_WORDS:
        problems.append(f"length is {words} words, need {floor} to {MAX_WORDS}")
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


def is_length(problem: str) -> bool:
    """A section that is too short. Deleting sentences cannot repair it, so it never blocks."""
    return problem.startswith("length is ")


def review(router, section: Section, facts: list[dict], llm: bool = True) -> list[str]:
    """llm=False: code checks only (length, numbers, quotes); no model reads the draft."""
    problems = code_checks(section, facts)
    if problems or not llm:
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


def review_script(router, title: str, sections: list[Section], concepts: list[dict],
                  llm: bool = True, facts: list[dict] | None = None) -> list[tuple[int, str]]:
    """Whole-script review. Section 0 means the script as a whole. llm=False: repeats only.

    facts: the sourced facts, so the editor can tell a sourced event from an imagined one."""
    found = repeated_sentences([s.narration for s in sections])
    if not llm:
        return found
    names = "; ".join(c["name"] for c in concepts)
    body = "\n\n".join(f"[Section {n}] {s.narration}" for n, s in enumerate(sections, 1))
    user = f"<topic>{title}</topic>\nConcepts: {names}\n"
    if facts:
        user += f"<facts>\n{format_facts(facts, True)}\n</facts>\n"
    user += f"<draft>\n{body}\n</draft>"
    result = router.ask(prompts.FINAL_REVIEW, user, ScriptReview, max_tokens=2500, effort="medium")
    found += [(i.section if 1 <= i.section <= len(sections) else 0,
               ("accuracy: " if i.accuracy else "") + i.problem) for i in result.issues]
    found += [(0, f"concept not explained: {c}") for c in result.missing_concepts]
    return found


def _key(sentence: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", sentence.lower()))


def cut_problems(router, narration: str, problems: list[str]) -> tuple[str, list[str], set[int]]:
    """Delete flagged sentences. Deleting can never add a claim.

    Returns (new narration, removed sentences, indexes of the problems solved).
    """
    numbered = "\n".join(f"{n}. {p}" for n, p in enumerate(problems, 1))
    user = f"<draft>\n{narration}\n</draft>\n<draft>\nProblems:\n{numbered}\n</draft>"
    answer = router.ask(prompts.CUT, user, Fixes, max_tokens=2000)
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", narration.strip()) if s]
    present = {_key(s) for s in sentences}
    drop, solved = set(), set()
    for fix in answer.fixes:
        keys = {_key(s) for s in fix.sentences} & present
        if keys and 1 <= fix.problem <= len(problems):
            drop |= keys
            solved.add(fix.problem - 1)
    removed = [s for s in sentences if _key(s) in drop]
    if sum(len(s.split()) for s in removed) > MAX_CUT_SHARE * len(narration.split()):
        return narration, [], set()
    return " ".join(s for s in sentences if _key(s) not in drop), removed, solved
