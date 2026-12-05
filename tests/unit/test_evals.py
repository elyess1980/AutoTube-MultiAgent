from agents.schemas import Claim, Section
from agents.specialists.review_agent.agent import code_checks
from evals.suites.run_evals import evaluate, load_cases
from orchestration.router import LLMError


def test_dataset_is_valid_and_guardrail_cases_pass():
    cases = load_cases()
    assert len(cases) >= 24 and len({c["id"] for c in cases}) == len(cases)
    report = evaluate([c for c in cases if c["category"] == "guardrails"], router=None)
    assert report["pass_rate"] == 1 and report["errors"] == 0


def test_review_cases_reach_the_model_except_the_number_case():
    """Otherwise a length or claim mistake in the fixture would fake a result."""
    for case in load_cases():
        if case["category"] == "review":
            section = Section(narration=case["narration"], visual_query="x",
                              claims=[Claim(**c) for c in case["claims"]])
            found = code_checks(section, case["facts"])
            if case["id"] == "review-printing-added":
                assert found == ["number 45 is not in any source quote"]
            else:
                assert found == [], case["id"]


def test_provider_failure_is_an_error_not_a_bad_answer():
    class Down:
        def ask(self, *args, **kwargs):
            raise LLMError("daily quota")

    cases = [c for c in load_cases() if c["category"] == "writer"]
    report = evaluate(cases, Down())
    assert report["errors"] == len(cases) and report["pass_rate"] == 0
