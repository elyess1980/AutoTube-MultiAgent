"""LangGraph: research -> plan -> write -> review. Progress is saved to files for resume."""

import json
import logging
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from agents.schemas import Section
from agents.specialists.research_agent.agent import (
    essential_concepts,
    read_sources,
    research,
    research_more,
)
from agents.specialists.review_agent.agent import (
    MAX_TOTAL,
    MIN_TOTAL,
    THIN_FACTS,
    THIN_TOTAL,
    cut_problems,
    is_length,
    review,
    review_script,
    section_floor,
)
from agents.specialists.writer_agent.agent import clean_narration, plan, write_section
from database import db
from orchestration.state import VideoStatus as S
from tools.definitions.http import ToolError

log = logging.getLogger("graph")


class State(TypedDict):
    video_id: int
    topic: str
    folder: str
    problems: list[str]


def _load(folder: str, name: str):
    path = Path(folder) / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _save(folder: str, name: str, data) -> None:
    path = Path(folder) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    partial.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    partial.replace(path)


def _advance(conn, video_id: int, old: S, new: S) -> None:
    if db.get_status(conn, video_id) is old:
        db.set_status(conn, video_id, new)


def _section_facts(facts: list[dict], planned: dict) -> list[dict]:
    by_id = {f["id"]: f for f in facts}
    chosen = [by_id[i] for i in planned["fact_ids"] if i in by_id]
    return (chosen or facts)[:10]


def _others(outline: dict, number: int) -> str:
    return "; ".join(s["heading"] for n, s in enumerate(outline["sections"], 1) if n != number)


def render_markdown(title: str, sections: list[dict], facts: list[dict],
                    unresolved: list[str]) -> str:
    by_id = {f["id"]: f for f in facts}
    words = sum(len(s["narration"].split()) for s in sections)
    lines = [f"# {title}", "", f"Words: {words} (about {words / 172:.1f} min, estimate)", ""]
    for problem in unresolved:
        lines.append(f"**UNRESOLVED:** {problem}  ")
    for s in sections:
        lines += [f"## {s['heading']}", "", s["narration"], ""]
        for claim in s["claims"]:
            urls = sorted({by_id[i]["url"] for i in claim["fact_ids"] if i in by_id})
            lines.append(f"- Claim: {claim['text']}  ")
            lines += [f"  Source: {u}" for u in urls]
            lines += [f'  Quote: "{by_id[i]["quote"]}"' for i in claim["fact_ids"] if i in by_id]
        lines.append("")
    return "\n".join(lines)


SHORT_AFTER_CUTS = 0.85
FINAL_ROUNDS = 1  # whole-script revision rounds (each costs tokens and waiting)
MAX_BOOSTS = 3  # sections per script that may trigger a new search (tokens are limited)


def length_problem(total: int, cut: bool, thin: bool = False) -> tuple[str, bool]:
    """(message, blocks). A script a little short only because wrong or repeated sentences were
    deleted is accurate, so it is shown as a warning; too long, or much too short, still blocks."""
    text = f"script is {total} words, need {MIN_TOTAL} to {MAX_TOTAL}"
    if MIN_TOTAL <= total <= MAX_TOTAL:
        return "", False
    if thin and THIN_TOTAL <= total < MIN_TOTAL:
        return text + " (short because the sources give few facts)", False
    if cut and total < MIN_TOTAL and total >= SHORT_AFTER_CUTS * MIN_TOTAL:
        return text + " (short because sentences were removed)", False
    return text, True


def add_sources(router, folder: Path, topic: str, urls: list[str]) -> int:
    """Links given by the person. Saved for the research step; when facts already exist, the new
    facts are added and the outline and drafts are dropped so the script is written again from all
    of them. Returns the number of new facts (0 when research has not run yet)."""
    saved = _load(str(folder), "sources.json") or []
    _save(str(folder), "sources.json", list(dict.fromkeys([*saved, *urls])))
    facts = _load(str(folder), "facts.json")
    if facts is None:
        return 0
    new = read_sources(router, topic, urls, facts)
    if new:
        _save(str(folder), "facts.json", facts + new)
        for name in ["outline.json", "boosted.json", *(p.name for p in folder.glob("draft_*.json"))]:
            (folder / name).unlink(missing_ok=True)
    return len(new)


def build_graph(router, conn, max_rounds: int = 2, llm_review: bool = True):
    def research_node(state: State):
        if _load(state["folder"], "facts.json") is None:
            concepts = _load(state["folder"], "concepts.json")
            if concepts is None:
                concepts = essential_concepts(router, state["topic"])
                _save(state["folder"], "concepts.json", concepts)
            _save(state["folder"], "facts.json",
                  research(router, state["topic"], concepts,
                           _load(state["folder"], "sources.json") or []))
        _advance(conn, state["video_id"], S.IDEA, S.RESEARCHED)
        return {}

    def plan_node(state: State):
        if _load(state["folder"], "outline.json") is None:
            facts = _load(state["folder"], "facts.json")
            concepts = _load(state["folder"], "concepts.json") or []
            outline = plan(router, state["topic"], facts, concepts)
            _save(state["folder"], "outline.json", outline.model_dump())
        return {}

    def write_node(state: State):
        folder = state["folder"]
        facts, outline = _load(folder, "facts.json"), _load(folder, "outline.json")
        for n, planned in enumerate(outline["sections"], 1):
            if _load(folder, f"draft_{n}.json") is None:
                log.info("writing section %d", n)
                section = write_section(router, outline["title"], planned,
                                        _section_facts(facts, planned),
                                        others=_others(outline, n), opening=n == 1)
                _save(folder, f"draft_{n}.json", section.model_dump())
        _advance(conn, state["video_id"], S.RESEARCHED, S.SCRIPTED)
        return {}

    def review_node(state: State):
        folder = state["folder"]
        facts, outline = _load(folder, "facts.json"), _load(folder, "outline.json")
        concepts = _load(folder, "concepts.json") or []
        planned_list = outline["sections"]
        drafts = [Section.model_validate(_load(folder, f"draft_{n}.json"))
                  for n in range(1, len(planned_list) + 1)]
        for n, draft in enumerate(drafts, 1):
            draft.narration = clean_narration(draft.narration)
            _save(folder, f"draft_{n}.json", draft.model_dump())

        def rewrite(n: int, problems: list[str]) -> None:
            planned = planned_list[n - 1]
            given = _section_facts(facts, planned)
            length = ("keep the narration between 160 and 200 words" if len(given) >= THIN_FACTS
                      else f"at most 200 words, at least {section_floor(len(given))}; the facts are"
                           " few, so write less and add nothing that they do not say")
            drafts[n - 1] = write_section(
                router, outline["title"], planned, given, drafts[n - 1].narration,
                [*problems, length], _others(outline, n), opening=n == 1)
            _save(folder, f"draft_{n}.json", drafts[n - 1].model_dump())

        boosted = set(_load(folder, "boosted.json") or [])  # kept between runs: no repeated search

        def boost(n: int) -> None:
            """The section was rejected: look for facts about it directly, once."""
            boosted.add(n)
            _save(folder, "boosted.json", sorted(boosted))
            planned = planned_list[n - 1]
            try:
                new = research_more(router, state["topic"], planned["heading"],
                                    {f["url"] for f in facts}, len(facts) + 1)
            except ToolError as exc:
                log.warning("section %d: no extra facts (%s)", n, exc)
                return
            if new:
                log.info("section %d: %d new facts found", n, len(new))
                used = [f["id"] for f in _section_facts(facts, planned)]  # before adding
                facts.extend(new)
                planned["fact_ids"] = [f["id"] for f in new] + used
                _save(folder, "facts.json", facts)
                _save(folder, "outline.json", outline)

        def check(n: int) -> list[str]:
            problems = review(router, drafts[n - 1], _section_facts(facts, planned_list[n - 1]),
                              llm_review)
            if problems and n not in boosted and len(boosted) < MAX_BOOSTS:
                boost(n)
            for round_number in range(max_rounds):
                if not problems:
                    break
                log.info("section %d, revision %d: %s", n, round_number + 1, problems)
                rewrite(n, problems)
                problems = review(router, drafts[n - 1],
                                  _section_facts(facts, planned_list[n - 1]), llm_review)
            return problems

        section_problems = {n: check(n) for n in range(1, len(drafts) + 1)}
        overall = review_script(router, outline["title"], drafts, concepts, llm_review, facts)
        for _ in range(FINAL_ROUNDS):
            flagged = sorted({n for n, _ in overall if n})
            if not flagged:
                break
            for n in flagged:
                problems = [p for m, p in overall if m in (n, 0)]
                log.info("section %d, final editor: %s", n, problems)
                rewrite(n, problems)
                section_problems[n] = check(n)
            overall = review_script(router, outline["title"], drafts, concepts, llm_review, facts)
        # What is left is solved by deleting sentences. Fact and accuracy problems that cannot be
        # deleted block the script; the others are shown to the person at the review.
        unresolved, warnings, removed = [], [], []
        if not llm_review:
            warnings.append("the model reviewer is OFF: only code checks ran, so unsourced details "
                            "may remain. Read every sentence yourself before approving")
        for n, draft in enumerate(drafts, 1):
            # deleting sentences can repair a wrong statement, never a short section: a short
            # section is shown to the person instead of stopping the whole video
            warnings += [f"section {n}: {p}" for p in section_problems[n] if is_length(p)]
            blocking = [(p, True) for p in section_problems[n] if not is_length(p)]
            blocking += [(p, p.startswith("accuracy: "))
                         for m, p in overall if m == n and not is_length(p)]
            if not blocking:
                continue
            text, cut, solved = cut_problems(router, draft.narration, [p for p, _ in blocking])
            draft.narration = text
            removed += [f"section {n}: {s}" for s in cut]
            for sentence in cut:
                log.info("section %d, removed: %s", n, sentence)
            for index, (problem, must_fix) in enumerate(blocking):
                if index not in solved:
                    (unresolved if must_fix else warnings).append(f"section {n}: {problem}")
            section_problems[n] = []
        for n, problem in overall:
            if not n:
                must_fix = problem.startswith("accuracy: ")  # a missing concept is shown, not blocking
                target = unresolved if must_fix else warnings
                target.append(f"script: {problem}")
        sections = [{**d.model_dump(), "heading": planned_list[n - 1]["heading"],
                     "problems": section_problems[n]} for n, d in enumerate(drafts, 1)]
        if sum(len(s["claims"]) for s in sections) < 4:
            unresolved.append("fewer than 4 sourced claims in the whole script")
        total = sum(len(s["narration"].split()) for s in sections)
        thin = any(len(_section_facts(facts, p)) < THIN_FACTS for p in planned_list)
        problem, is_blocking = length_problem(total, bool(removed), thin)
        if problem:
            (unresolved if is_blocking else warnings).append(problem)
        _save(folder, "script.json", {"title": outline["title"], "sections": sections,
                                      "warnings": warnings, "removed": removed})
        (Path(folder) / "script.md").write_text(
            render_markdown(outline["title"], sections, facts, unresolved)
            + "".join(f"\nWARNING: {w}" for w in warnings)
            + "".join(f"\nREMOVED: {r}" for r in removed), encoding="utf-8")
        if not unresolved:
            _advance(conn, state["video_id"], S.SCRIPTED, S.REVIEWED)
        return {"problems": unresolved}

    graph = StateGraph(State)
    nodes = [("research", research_node), ("plan", plan_node), ("write", write_node),
             ("review", review_node)]
    previous = START
    for name, node in nodes:
        graph.add_node(name, node)
        graph.add_edge(previous, name)
        previous = name
    graph.add_edge(previous, END)
    return graph.compile()


def archive_attempt(folder: Path) -> Path | None:
    """Move the previous attempt aside so it can be compared with the new one."""
    files = [p for p in folder.glob("*") if p.is_file()] if folder.exists() else []
    if not files:
        return None
    number = 1
    while (folder / f"old_{number}").exists():
        number += 1
    target = folder / f"old_{number}"
    target.mkdir()
    for path in files:
        path.rename(target / path.name)
    return target
