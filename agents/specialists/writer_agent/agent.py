"""Plans and writes the script from verified facts only. Has no tools."""

from agents.schemas import Outline, Section
from prompts.library import prompts


def format_facts(facts: list[dict], with_quotes: bool) -> str:
    return "\n".join(
        f"{f['id']}: {f['fact']}" + (f' | quote: "{f["quote"]}"' if with_quotes else "")
        for f in facts
    )


def plan(router, topic: str, facts: list[dict]) -> Outline:
    user = f"<topic>{topic}</topic>\n<facts>\n{format_facts(facts, False)}\n</facts>"
    outline = router.ask(prompts.OUTLINE, user, Outline, max_tokens=2000)
    outline.sections = outline.sections[:6]
    return outline


def write_section(router, title: str, planned: dict, facts: list[dict],
                  draft: str = "", problems: list[str] | None = None) -> Section:
    user = (
        f"<topic>{title}</topic>\nSection: {planned['heading']}. Goal: {planned['goal']}\n"
        f"<facts>\n{format_facts(facts, True)}\n</facts>"
    )
    if problems:
        user += f"\n<draft>\n{draft}\n</draft>\nFix these problems: " + "; ".join(problems)[:1200]
    return router.ask(prompts.WRITE, user, Section, max_tokens=2200)
