"""Structured outputs. No defaults and no extra fields (strict mode)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TopicIdeas(Strict):
    topics: list[str]


class TrendingIdea(Strict):
    topic: str
    signal: str  # the listed headline or story this topic comes from, copied exactly


class TrendingIdeas(Strict):
    ideas: list[TrendingIdea]


class Queries(Strict):
    queries: list[str]


class Picks(Strict):
    urls: list[str]


class ExtractedFact(Strict):
    fact: str
    quote: str


class Extraction(Strict):
    facts: list[ExtractedFact]


class PlannedSection(Strict):
    heading: str
    goal: str
    fact_ids: list[str]


class Outline(Strict):
    title: str
    sections: list[PlannedSection]


class Claim(Strict):
    text: str
    fact_ids: list[str]


class Section(Strict):
    narration: str
    claims: list[Claim]
    visual_query: str


class Review(Strict):
    verdict: Literal["pass", "revise"]
    problems: list[str]


class Concept(Strict):
    name: str
    query: str


class Query(Strict):
    query: str


class Concepts(Strict):
    concepts: list[Concept]


class Issue(Strict):
    section: int
    problem: str
    accuracy: bool


class ScriptReview(Strict):
    missing_concepts: list[str]
    issues: list[Issue]


class Scene(Strict):
    start: int
    kind: Literal["flow", "list", "compare", "statement"]
    title: str
    items: list[str]


class VisualPlan(Strict):
    scenes: list[Scene]


class RatedTopic(Strict):
    number: int
    french: str
    difficulty: Literal["facile", "moyen", "difficile"]
    visuals: int
    reason: str


class RatedTopics(Strict):
    topics: list[RatedTopic]


class Fix(Strict):
    problem: int
    sentences: list[str]


class Fixes(Strict):
    fixes: list[Fix]
