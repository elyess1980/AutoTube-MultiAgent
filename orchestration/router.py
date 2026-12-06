"""Groq client: strict JSON schema, token pacing, bounded retries, one fallback model."""

import json
import logging
import os
import time
import urllib.error
import urllib.request
from collections import deque

from pydantic import BaseModel, ValidationError

from tools.definitions.http import tls_context

URL = "https://api.groq.com/openai/v1/chat/completions"
TPM = 8000  # account limit per model, tokens per minute
MAX_WAIT = 900  # a rate limit up to 15 min is waited out; longer is likely the daily quota
MAX_TOTAL_WAIT = 1500  # never wait more than 25 min in one run
log = logging.getLogger("router")


class LLMError(Exception):
    pass


class BudgetExceeded(LLMError):
    pass


class _Retry(Exception):
    def __init__(self, wait: float, reason: str):
        super().__init__(reason)
        self.wait = wait


def strict_schema(model: type[BaseModel]) -> dict:
    """Inline references and drop titles so the schema suits strict mode."""
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def clean(node):
        if isinstance(node, list):
            return [clean(n) for n in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return clean(defs[node["$ref"].split("/")[-1]])
        out = {k: clean(v) for k, v in node.items() if k != "title"}
        if "properties" in node:  # a field may itself be called "title"
            out["properties"] = {k: clean(v) for k, v in node["properties"].items()}
        return out

    return clean(raw)


def post(payload: dict) -> tuple[int, dict, str]:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        raise LLMError("GROQ_API_KEY is missing (run with: uv run --env-file .env ...)")
    request = urllib.request.Request(
        URL,
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "User-Agent": "AutoTube-MultiAgent/0.1"},
    )
    handler = urllib.request.HTTPSHandler(context=tls_context())
    try:
        with urllib.request.build_opener(handler).open(request, timeout=120) as response:
            return response.status, dict(response.headers), response.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read().decode(errors="replace")


class ModelRouter:
    def __init__(self, primary: str, fallback: str, token_budget: int = 150_000,
                 transport=post, sleep=time.sleep, clock=time.monotonic):
        self.models = [primary, fallback]
        self.token_budget = token_budget
        self.transport, self.sleep, self.clock = transport, sleep, clock
        self.window = {m: deque() for m in self.models}
        self.tokens_used = 0
        self.fallbacks_used = 0
        self.waited = 0.0

    def _pace(self, model: str, estimate: int) -> None:
        window = self.window[model]
        while True:
            now = self.clock()
            while window and now - window[0][0] >= 60:
                window.popleft()
            if not window or sum(t for _, t in window) + estimate <= TPM:
                return
            wait = 60 - (now - window[0][0])
            log.info("pacing %s: waiting %.0f s", model, wait)
            self.sleep(wait)

    def _once(self, model: str, payload: dict, schema: type[BaseModel], estimate: int):
        self._pace(model, estimate)
        try:
            status, headers, body = self.transport({**payload, "model": model})
        except OSError as exc:
            raise _Retry(5, f"network: {type(exc).__name__}") from None
        headers = {k.lower(): v for k, v in headers.items()}
        if status == 429:
            wait = float(headers.get("retry-after", 30))
            raise _Retry(wait, f"rate limit, retry after {wait:.0f} s")
        if status >= 500:
            raise _Retry(5, f"provider error {status}")
        if status == 400 and "json_validate_failed" in body:
            raise _Retry(0, "model could not produce valid JSON")  # a try again may work
        if status != 200:
            raise LLMError(f"{model}: HTTP {status}: {body[:300]}")
        data = json.loads(body)
        used = data.get("usage", {}).get("total_tokens", estimate)
        self.tokens_used += used
        self.window[model].append((self.clock(), used))
        choice = data["choices"][0]
        if choice.get("finish_reason") == "length":
            raise _Retry(0, "answer was cut off")
        try:
            return schema.model_validate_json(choice["message"]["content"] or "")
        except ValidationError:
            raise _Retry(0, "answer did not match the schema") from None

    def ask(self, system: str, user: str, schema: type[BaseModel], max_tokens: int = 2000,
            effort: str = "low"):
        estimate = (len(system) + len(user)) // 3 + max_tokens
        if estimate > TPM:
            raise LLMError(f"request too large for the per-minute limit ({estimate} tokens)")
        if self.tokens_used + estimate > self.token_budget:
            raise BudgetExceeded(f"run budget reached: {self.tokens_used} tokens used")
        payload = {
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "temperature": 0.3,
            "max_completion_tokens": max_tokens,
            "reasoning_effort": effort,
            "include_reasoning": False,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": schema.__name__, "strict": True, "schema": strict_schema(schema)}},
        }
        last = "unknown"
        for index, model in enumerate(self.models):
            for _ in range(3):
                try:
                    result = self._once(model, payload, schema, estimate)
                    self.fallbacks_used += index
                    return result
                except _Retry as exc:
                    last = f"{model}: {exc}"
                    log.warning("%s", last)
                    if exc.wait > MAX_WAIT or self.waited + exc.wait > MAX_TOTAL_WAIT:
                        break  # likely the daily quota: do not loop
                    if exc.wait >= 30:
                        log.warning("waiting %.0f s for the provider limit; the run continues",
                                    exc.wait)
                    self.waited += exc.wait
                    self.sleep(exc.wait)
        raise LLMError(f"all models failed. Last: {last}")
