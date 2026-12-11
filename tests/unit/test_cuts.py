from agents import schemas as sc
from agents.specialists.review_agent.agent import cut_problems

TEXT = " ".join(f"This is sentence number {word} of the section." for word in
                ("one", "two", "three", "four", "five", "six"))


def router(*sentences):
    class Router:
        def ask(self, *args, **kwargs):
            return sc.Fixes(fixes=[sc.Fix(problem=1, sentences=list(sentences)),
                                   sc.Fix(problem=2, sentences=[])])

    return Router()


def test_flagged_sentence_is_deleted_and_only_that_problem_is_solved():
    text, removed, solved = cut_problems(
        router("this is sentence number two of the section"), TEXT, ["a", "b"])
    assert "number two" not in text and "number three" in text
    assert len(removed) == 1 and solved == {0}


def test_an_invented_sentence_solves_nothing():
    assert cut_problems(router("Something else entirely."), TEXT, ["a"]) == (TEXT, [], set())


def test_a_large_deletion_is_refused():
    sentences = TEXT.split(". ")[:4]
    assert cut_problems(router(*sentences), TEXT, ["a"]) == (TEXT, [], set())


def test_a_script_slightly_short_after_cuts_is_a_warning_not_a_block():
    from orchestration.graph import length_problem
    assert length_problem(1000, False) == ("", False)
    assert length_problem(823, True)[1] is False
    assert length_problem(823, False)[1] is True
    assert length_problem(600, True)[1] is True
    assert length_problem(1500, True)[1] is True


def test_few_facts_allow_a_shorter_section_and_script():
    from agents.schemas import Section
    from agents.specialists.review_agent.agent import code_checks, section_floor
    from orchestration.graph import length_problem

    assert section_floor(3) == 130 and section_floor(2) == 100 and section_floor(0) == 60
    short = Section(narration="word " * 110, visual_query="v", claims=[])
    fact = {"id": "F1", "fact": "f", "quote": "q", "url": "https://a.org"}
    assert code_checks(short, [fact, fact]) == []  # two facts: 110 words is accepted
    assert code_checks(short, [fact] * 3)  # three facts: 110 words is too short
    assert length_problem(700, False, thin=True)[1] is False
    assert length_problem(700, False, thin=False)[1] is True
    assert length_problem(500, False, thin=True)[1] is True


def test_a_section_a_few_words_under_the_floor_is_accepted():
    from agents.schemas import Section
    from agents.specialists.review_agent.agent import code_checks

    fact = {"id": "F1", "fact": "f", "quote": "q", "url": "https://a.org"}
    facts = [fact] * 3  # floor 130
    assert code_checks(Section(narration="word " * 128, visual_query="v", claims=[]), facts) == []
    assert code_checks(Section(narration="word " * 100, visual_query="v", claims=[]), facts)
