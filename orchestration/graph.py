"""LangGraph: research -> plan -> write -> review. Progress is saved to files for resume."""

import json
import logging
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from agents.schemas import Section
from agents.specialists.research_agent.agent import research
from agents.specialists.review_agent.agent import review
from agents.specialists.writer_agent.agent import plan, write_section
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


def render_markdown(title: str, sections: list[dict], facts: list[dict]) -> str:
    by_id = {f["id"]: f for f in facts}
    words = sum(len(s["narration"].split()) for s in sections)
    lines = [f"# {title}", "", f"Words: {words} (about {words / 172:.1f} min, estimate)", ""]
    for s in sections:
        lines += [f"## {s['heading']}", "", s["narration"], ""]
        if s["problems"]:
            lines += ["**UNRESOLVED:** " + "; ".join(s["problems"]), ""]
        for claim in s["claims"]:
            urls = sorted({by_id[i]["url"] for i in claim["fact_ids"] if i in by_id})
            lines.append(f"- Claim: {claim['text']}  ")
            lines += [f"  Source: {u}" for u in urls]
            lines += [f'  Quote: "{by_id[i]["quote"]}"' for i in claim["fact_ids"] if i in by_id]
        lines.append("")
    return "\n".join(lines)


def build_graph(router, conn, max_rounds: int = 2):
    def research_node(state: State):
        if _load(state["folder"], "facts.json") is None:
            _save(state["folder"], "facts.json", research(router, state["topic"]))
        _advance(conn, state["video_id"], S.IDEA, S.RESEARCHED)
        return {}

    def plan_node(state: State):
        if _load(state["folder"], "outline.json") is None:
            facts = _load(state["folder"], "facts.json")
            outline = plan(router, state["topic"], facts)
            _save(state["folder"], "outline.json", outline.model_dump())
        return {}

    def write_node(state: State):
        folder = state["folder"]
        facts, outline = _load(folder, "facts.json"), _load(folder, "outline.json")
        for n, planned in enumerate(outline["sections"], 1):
            if _load(folder, f"draft_{n}.json") is None:
                log.info("writing section %d", n)
                section = write_section(router, outline["title"], planned,
                                        _section_facts(facts, planned))
                _save(folder, f"draft_{n}.json", section.model_dump())
        _advance(conn, state["video_id"], S.RESEARCHED, S.SCRIPTED)
        return {}

    def review_node(state: State):
        folder = state["folder"]
        facts, outline = _load(folder, "facts.json"), _load(folder, "outline.json")
        sections, unresolved = [], []
        for n, planned in enumerate(outline["sections"], 1):
            chosen = _section_facts(facts, planned)
            section = Section.model_validate(_load(folder, f"draft_{n}.json"))
            problems = review(router, section, chosen)
            for round_number in range(max_rounds):
                if not problems:
                    break
                log.info("section %d, revision %d: %s", n, round_number + 1, problems)
                section = write_section(router, outline["title"], planned, chosen,
                                        section.narration, problems)
                _save(folder, f"draft_{n}.json", section.model_dump())
                problems = review(router, section, chosen)
            unresolved += [f"section {n}: {p}" for p in problems]
            sections.append({**section.model_dump(), "heading": planned["heading"],
                             "problems": problems})
        if sum(len(s["claims"]) for s in sections) < 4:
            unresolved.append("fewer than 4 sourced claims in the whole script")
        _save(folder, "script.json", {"title": outline["title"], "sections": sections})
        (Path(folder) / "script.md").write_text(
            render_markdown(outline["title"], sections, facts), encoding="utf-8")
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
