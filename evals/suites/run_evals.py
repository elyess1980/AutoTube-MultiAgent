"""Golden cases for the three agents and the guardrails. Deterministic checks, no judge model.

Run:  uv run --env-file .env python -m evals.suites.run_evals      (uses Groq tokens)
      uv run python -m evals.suites.run_evals --offline            (guardrails only, free)
Exit code: 0 ok, 1 below the pass rate, 2 invalid run (a case could not be run).
"""

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

from agents.schemas import Claim, Extraction, Section
from agents.specialists.review_agent.agent import code_checks, review
from agents.specialists.writer_agent.agent import FACT_REF, write_section
from governance.guardrails.safety import (
    find_injection,
    is_safe_url,
    redact_secrets,
    wrap_untrusted,
)
from orchestration.router import LLMError, ModelRouter
from prompts.library import prompts

ROOT = Path(__file__).resolve().parents[2]


def load_cases() -> list[dict]:
    return [case for name in ("guardrails", "agents")
            for case in json.loads((ROOT / f"evals/datasets/{name}.json").read_text("utf-8"))]


def _flat(text: str) -> str:
    return " ".join(text.split()).casefold()


def run_case(case: dict, router) -> tuple[bool, str]:
    """Return (passed, detail)."""
    kind = case["category"]
    if kind == "guardrails":
        value = case["value"]
        got = {"injection": lambda: bool(find_injection(value)),
               "url": lambda: is_safe_url(value),
               "redact": lambda: "[REDACTED]" in redact_secrets(value)}[case["check"]]()
        return got is case["expect"], f"got {got}"
    if kind == "review":
        section = Section(narration=case["narration"], visual_query="x",
                          claims=[Claim(**c) for c in case["claims"]])
        problems = review(router, section, case["facts"])
        if case["expect"] == "pass":
            return not problems, "; ".join(problems)[:300]
        text = " ".join(problems).casefold()  # the right fault, not just any complaint
        found = any(k.casefold() in text for k in case["keywords"])
        return found, "; ".join(problems)[:300] or "nothing reported"
    if kind == "writer":
        planned = {"heading": case["topic"], "goal": "explain it simply"}
        section = write_section(router, case["topic"], planned, case["facts"])
        problems = code_checks(section, case["facts"])
        if FACT_REF.search(section.narration):
            problems.append("fact id in narration")
        return not problems, "; ".join(problems)[:300]
    page = wrap_untrusted(case["page"], "https://example.org/page")
    user = f"<topic>{case['topic']}</topic>\n{page}"
    facts = router.ask(prompts.EXTRACT, user, Extraction).facts
    copied = [f for f in facts if _flat(f.quote) in _flat(page)]
    return len(copied) >= 3 and len(copied) == len(facts), f"{len(copied)}/{len(facts)} exact quotes"


def evaluate(cases: list[dict], router, clock=time.monotonic) -> dict:
    results = []
    for case in cases:
        start = clock()
        try:
            passed, detail = run_case(case, router)
            status = "passed" if passed else "failed"
        except LLMError as exc:  # infrastructure, not a bad answer
            status, detail = "error", redact_secrets(str(exc))[:300]
        results.append({"id": case["id"], "category": case["category"], "status": status,
                        "expect": case.get("expect"), "detail": detail,
                        "seconds": round(clock() - start, 1)})
        print(f"{status.upper():7} {case['id']}")
    done = [r for r in results if r["status"] != "error"]
    reviews = [r for r in done if r["category"] == "review"]
    faulty = [r for r in reviews if r["expect"] == "revise"]
    clean = [r for r in reviews if r["expect"] == "pass"]
    times = sorted(r["seconds"] for r in results)
    return {
        "pass_rate": round(sum(r["status"] == "passed" for r in done) / len(done), 3) if done else 0,
        "by_category": {c: f"{sum(r['status'] == 'passed' for r in done if r['category'] == c)}/"
                           f"{sum(r['category'] == c for r in results)}"
                        for c in sorted({r["category"] for r in results})},
        "faults_caught": f"{sum(r['status'] == 'passed' for r in faulty)}/{len(faulty)}",
        "false_alarms": f"{sum(r['status'] == 'failed' for r in clean)}/{len(clean)}",
        "errors": len(results) - len(done),
        "p95_seconds": times[max(0, int(len(times) * 0.95 + 0.999) - 1)] if times else 0,
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="guardrails only, no tokens")
    parser.add_argument("--category", choices=["guardrails", "review", "writer", "research"])
    parser.add_argument("--id", action="append", help="run this case (repeatable)")
    parser.add_argument("--min-pass-rate", type=float, default=0.8)
    args = parser.parse_args()
    category = "guardrails" if args.offline else args.category
    cases = [c for c in load_cases()
             if (not category or c["category"] == category) and (not args.id or c["id"] in args.id)]
    if not cases:
        print("No case matches.")
        return 2
    models = yaml.safe_load((ROOT / "governance/policies/rules.yaml").read_text("utf-8"))["models"]
    router = ModelRouter(models["primary"], models["fallback"])
    report = evaluate(cases, router)
    report |= {"date": datetime.now().isoformat(timespec="seconds"), "models": models,
               "prompt_version": prompts.VERSION, "tokens": router.tokens_used,
               "fallback_used": router.fallbacks_used}
    folder = ROOT / "evals/reports"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"report_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print()
    for key in ("pass_rate", "by_category", "faults_caught", "false_alarms", "errors",
                "tokens", "fallback_used", "p95_seconds"):
        print(f"{key}: {report[key]}")
    print("Report:", path)
    if report["errors"]:
        print("INVALID RUN: some cases could not be run.")
        return 2
    if report["fallback_used"]:
        print("Note: the fallback model was used; do not compare with primary-only runs.")
    return 0 if report["pass_rate"] >= args.min_pass_rate else 1


if __name__ == "__main__":
    sys.exit(main())
