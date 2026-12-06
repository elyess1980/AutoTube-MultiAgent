import json

import pytest

from agents.schemas import Outline, Queries, Section
from agents.specialists.review_agent.agent import code_checks
from orchestration.router import BudgetExceeded, LLMError, ModelRouter, strict_schema


def ok(content, tokens=100):
    body = {"choices": [{"finish_reason": "stop", "message": {"content": content}}],
            "usage": {"total_tokens": tokens}}
    return 200, {}, json.dumps(body)


def make(responses, **kwargs):
    seen, slept, now = [], [], [0.0]

    def transport(payload):
        seen.append(payload["model"])
        return responses.pop(0)

    def sleep(seconds):
        slept.append(seconds)
        now[0] += seconds

    router = ModelRouter("big", "small", transport=transport, sleep=sleep,
                         clock=lambda: now[0], **kwargs)
    return router, seen, slept


GOOD = '{"queries": ["a"]}'


def test_strict_schema_is_closed_and_inlined():
    schema = strict_schema(Outline)
    assert "$ref" not in json.dumps(schema)
    assert "title" in schema["properties"] and "title" in schema["required"]
    item = schema["properties"]["sections"]["items"]
    assert item["additionalProperties"] is False


def test_short_rate_limit_is_waited():
    router, seen, slept = make([(429, {"Retry-After": "7"}, ""), ok(GOOD)])
    assert router.ask("s", "u", Queries).queries == ["a"]
    assert seen == ["big", "big"] and slept == [7.0]


def test_daily_limit_switches_model_without_waiting():
    router, seen, slept = make([(429, {"retry-after": "3600"}, ""), ok(GOOD)])
    router.ask("s", "u", Queries)
    assert seen == ["big", "small"] and slept == []
    assert router.fallbacks_used == 1


def test_all_failing_stops():
    router, seen, _ = make([(500, {}, "")] * 6)
    with pytest.raises(LLMError):
        router.ask("s", "u", Queries)
    assert len(seen) == 6


def test_pacing_respects_tokens_per_minute():
    router, _, slept = make([ok(GOOD, 7000), ok(GOOD)])
    router.ask("s", "u", Queries)
    router.ask("s", "u", Queries)
    assert slept == [60]


def test_budget_and_size_limits():
    router, seen, _ = make([], token_budget=100)
    with pytest.raises(BudgetExceeded):
        router.ask("s", "u", Queries)
    with pytest.raises(LLMError):
        router.ask("s", "u" * 40000, Queries)
    assert seen == []


def test_invented_number_and_unknown_fact_are_caught():
    facts = [{"id": "F1", "url": "https://a.org", "quote": "It has 12 layers."}]
    section = Section(narration="word " * 180 + "It has 96 layers.", visual_query="v",
                      claims=[{"text": "c", "fact_ids": ["F9"]}])
    problems = " ".join(code_checks(section, facts))
    assert "96" in problems and "source not from research" in problems


def test_a_ten_minute_limit_is_waited_out_not_switched():
    router, seen, slept = make([(429, {"retry-after": "562"}, ""), ok(GOOD)])
    router.ask("s", "u", Queries)
    assert seen == ["big", "big"] and slept == [562.0]
    assert router.fallbacks_used == 0


def test_total_waiting_in_one_run_is_capped():
    router, seen, slept = make([(429, {"retry-after": "800"}, "")] * 2 + [ok(GOOD)])
    router.ask("s", "u", Queries)
    assert slept == [800.0] and seen == ["big", "big", "small"]


def test_invalid_json_error_is_retried_not_fatal():
    bad = (400, {}, '{"error":{"code":"json_validate_failed"}}')
    router, seen, _ = make([bad, ok(GOOD)])
    assert router.ask("s", "u", Queries).queries == ["a"]
    assert seen == ["big", "big"]
