"""LangGraph: research -> plan -> write -> review. Progress is saved to files for resume."""

import json
import logging
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from agents.schemas import Section
from agents.specialists.research_agent.agent import essential_concepts, research
from agents.specialists.review_agent.agent import (
    MAX_TOTAL,
    MIN_TOTAL,
    cut_problems,
    review,
    review_script,
)
from agents.specialists.writer_agent.agent import clean_narration, plan, write_section
from database import db
from orchestration.state import VideoStatus as S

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
    chosen = [f for f in facts if f["id"] in planned["fact_ids"]]
    return (chosen or facts)[:8]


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


def length_problem(total: int, cut: bool) -> tuple[str, bool]:
    """(message, blocks). A script a little short only because wrong or repeated sentences were
    deleted is accurate, so it is shown as a warning; too long, or much too short, still blocks."""
    text = f"script is {total} words, need {MIN_TOTAL} to {MAX_TOTAL}"
    if MIN_TOTAL <= total <= MAX_TOTAL:
        return "", False
    if cut and total < MIN_TOTAL and total >= SHORT_AFTER_CUTS * MIN_TOTAL:
        return text + " (short because sentences were removed)", False
    return text, True


def build_graph(router, conn, max_rounds: int = 2):
    def research_node(state: State):
        if _load(state["folder"], "facts.json") is None:
            concepts = _load(state["folder"], "concepts.json")
            if concepts is None:
                concepts = essential_concepts(router, state["topic"])
                _save(state["folder"], "concepts.json", concepts)
            _save(state["folder"], "facts.json", research(router, state["topic"], concepts))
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
            drafts[n - 1] = write_section(
                router, outline["title"], planned, _section_facts(facts, planned),
                drafts[n - 1].narration,
                [*problems, "keep the narration between 160 and 200 words"], _others(outline, n),
                opening=n == 1)
            _save(folder, f"draft_{n}.json", drafts[n - 1].model_dump())

        def check(n: int) -> list[str]:
            problems = review(router, drafts[n - 1], _section_facts(facts, planned_list[n - 1]))
            for round_number in range(max_rounds):
                if not problems:
                    break
                log.info("section %d, revision %d: %s", n, round_number + 1, problems)
                rewrite(n, problems)
                problems = review(router, drafts[n - 1],
                                  _section_facts(facts, planned_list[n - 1]))
            return problems

        section_problems = {n: check(n) for n in range(1, len(drafts) + 1)}
        overall = review_script(router, outline["title"], drafts, concepts)
        for _ in range(2):  # at most two whole-script revision rounds
            flagged = sorted({n for n, _ in overall if n})
            if not flagged:
                break
            for n in flagged:
                problems = [p for m, p in overall if m in (n, 0)]
                log.info("section %d, final editor: %s", n, problems)
                rewrite(n, problems)
                section_problems[n] = check(n)
            overall = review_script(router, outline["title"], drafts, concepts)
        # What is left is solved by deleting sentences. Fact and accuracy problems that cannot be
        # deleted block the script; the others are shown to the person at the review.
        unresolved, warnings, removed = [], [], []
        for n, draft in enumerate(drafts, 1):
            blocking = [(p, True) for p in section_problems[n]]
            blocking += [(p, p.startswith("accuracy: ")) for m, p in overall if m == n]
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
                must_fix = problem.startswith(("accuracy: ", "concept not explained"))
                target = unresolved if must_fix else warnings
                target.append(f"script: {problem}")
        sections = [{**d.model_dump(), "heading": planned_list[n - 1]["heading"],
                     "problems": section_problems[n]} for n, d in enumerate(drafts, 1)]
        if sum(len(s["claims"]) for s in sections) < 4:
            unresolved.append("fewer than 4 sourced claims in the whole script")
        total = sum(len(s["narration"].split()) for s in sections)
        problem, is_blocking = length_problem(total, bool(removed))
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
