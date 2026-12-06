import pytest

from agents import schemas as sc
from agents.specialists.writer_agent.agent import weak_opening, write_section
from prompts.library import prompts


@pytest.mark.parametrize("text", [
    "In this video we explain how engines work. More text.",
    "Welcome back! Today we look at engines.",
    "Have you ever wondered how a fridge works? It does.",
    " ".join(["word"] * 30) + ". Next.",
])
def test_weak_openings_are_found(text):
    assert weak_opening(text)


def test_a_concrete_short_opening_is_accepted():
    assert weak_opening("Your room gets cold, yet the heat does not vanish. Here is why.") == ""


class Router:
    def __init__(self, texts):
        self.texts, self.users = list(texts), []

    def ask(self, system, user, schema, **kwargs):
        self.users.append(user)
        return sc.Section(narration=self.texts.pop(0), visual_query="x",
                          claims=[sc.Claim(text="c", fact_ids=["F1"])])


PLANNED = {"heading": "H", "goal": "G"}


def test_opening_gets_the_hook_rules_and_one_retry_when_weak():
    router = Router(["Welcome to the show. Text.", "Your room gets cold. Text."])
    section = write_section(router, "T", PLANNED, [], opening=True)
    assert section.narration.startswith("Your room")
    assert len(router.users) == 2 and prompts.HOOK in router.users[0]


def test_other_sections_get_no_hook_and_no_retry():
    router = Router(["Welcome to the show. Text."])
    write_section(router, "T", PLANNED, [])
    assert len(router.users) == 1 and prompts.HOOK not in router.users[0]


def test_a_second_weak_opening_is_kept_not_blocked():
    router = Router(["Welcome. A.", "Hello again. B."])
    assert write_section(router, "T", PLANNED, [], opening=True).narration.startswith("Welcome")
