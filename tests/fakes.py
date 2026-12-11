"""Fake model for pipeline tests."""

from agents import schemas as sc

QUOTE_A = "A language model predicts the next token in a sequence."
QUOTE_B = "Graphics processors perform many operations in parallel."


class FakeRouter:
    def __init__(self, verdicts=None):
        self.verdicts = list(verdicts or [])
        self.calls: list[str] = []

    def ask(self, system, user, schema, **kwargs):
        self.calls.append(schema.__name__)
        if schema is sc.Concepts:
            return sc.Concepts(concepts=[sc.Concept(name="tokens", query="language models")])
        if schema is sc.ScriptReview:
            return sc.ScriptReview(missing_concepts=[], issues=[])
        if schema is sc.Fixes:
            return sc.Fixes(fixes=[])
        if schema is sc.Query:
            return sc.Query(query="language models")
        if schema is sc.Picks:
            return sc.Picks(urls=["https://a.org/1", "https://b.org/2", "https://invented.org"])
        if schema is sc.Extraction:
            quote = QUOTE_A if QUOTE_A in user else QUOTE_B
            good = sc.ExtractedFact(fact="f", quote=quote)
            invented = sc.ExtractedFact(fact="x", quote="This sentence is not on the page at all.")
            return sc.Extraction(facts=[good, good, good, invented])
        if schema is sc.Outline:
            section = sc.PlannedSection(heading="H", goal="G", fact_ids=["F1", "F4"])
            return sc.Outline(title="T", sections=[section] * 6)
        if schema is sc.Section:
            return sc.Section(narration="word. " * 180, visual_query="chip",
                              claims=[sc.Claim(text="c", fact_ids=["F1"])])
        verdict = self.verdicts.pop(0) if self.verdicts else "pass"
        return sc.Review(verdict=verdict, problems=[] if verdict == "pass" else ["unsupported"])
