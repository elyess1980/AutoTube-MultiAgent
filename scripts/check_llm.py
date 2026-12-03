"""Live check: strict structured output, 3 tries per model."""

from pydantic import BaseModel, ConfigDict

from governance.guardrails.safety import redact_secrets, setup_logging
from orchestration.router import LLMError, ModelRouter


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capital: str


def main():
    setup_logging()
    for model in ("openai/gpt-oss-120b", "openai/gpt-oss-20b"):
        ok = 0
        for _ in range(3):
            router = ModelRouter(model, model)
            try:
                answer = router.ask("Answer briefly.", "Capital of France?", Answer, max_tokens=600)
                ok += "paris" in answer.capital.lower()
            except LLMError as exc:
                print("error:", redact_secrets(str(exc)))
        print(f"{model}: {ok}/3")


if __name__ == "__main__":
    main()
