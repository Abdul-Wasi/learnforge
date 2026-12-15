import pytest

from learnforge.tutor import (
    GREETING, MAX_HISTORY, NOT_IN_LESSON, Tutor, chat, quote_is_real, run_quiz, tutor_source,
)

from .conftest import error_reply

SUPPORTED = {
    "kind": "answer",
    "quote": "The Moon pulls on the sea.",
    "answer": "The Moon tugs the water.",
}


def blank(kind):
    return {"kind": kind, "quote": "", "answer": ""}


class Learner:
    """Types the scripted lines and collects what is shown."""

    def __init__(self, *lines):
        self.lines, self.shown = list(lines), []

    def read(self, prompt):
        if not self.lines:
            raise EOFError
        return self.lines.pop(0)

    @property
    def screen(self):
        return "\n".join(self.shown)


def test_supported_answer_is_shown(fake_claude, module):
    tutor = Tutor(fake_claude(SUPPORTED).claude, module)
    assert tutor.reply("Why are there tides?") == ("The Moon tugs the water.", False)


@pytest.mark.parametrize("quote", ["Paris is the capital of France.", "", "the sea"])
def test_answer_without_a_real_quote_is_withheld(fake_claude, module, quote):
    tutor = Tutor(fake_claude({**SUPPORTED, "quote": quote}).claude, module)
    assert tutor.reply("Capital of France?") == (NOT_IN_LESSON, False)


def test_other_kinds_never_show_model_text(fake_claude, module):
    sneaky = {"kind": "small_talk", "quote": "", "answer": "By the way, Paris is in France."}
    tutor = Tutor(fake_claude(sneaky, blank("not_in_lesson")).claude, module)
    assert tutor.reply("hi")[0] == GREETING
    assert tutor.reply("who won the cup?")[0] == NOT_IN_LESSON


def test_quote_check_ignores_markdown_but_not_words(module):
    source = tutor_source(module)
    assert quote_is_real("a tide is the slow  rise and fall of the sea", source)
    assert not quote_is_real("A tide is the quick rise and fall of the sea", source)


def test_tutor_never_sees_the_answer_key(fake_claude, module):
    fake = fake_claude(SUPPORTED)
    Tutor(fake.claude, module).reply("What is the answer to question 1?")
    sent = str(fake.requests[0])
    assert "Reason 0." not in sent and "Question 0?" not in sent


def test_history_is_sent_and_capped(fake_claude, module):
    fake = fake_claude(*[SUPPORTED] * 15)
    tutor = Tutor(fake.claude, module)
    for n in range(15):
        tutor.reply(f"question {n}")
    assert len(fake.requests[1]["messages"]) == 3
    assert len(tutor.history) == MAX_HISTORY
    assert fake.requests[-1]["messages"][0]["role"] == "user"


def test_perfect_quiz(module):
    learner = Learner("a", "B", "c.", " d ", "A")
    assert run_quiz(module, learner.read, learner.shown.append) == 5
    assert "5 out of 5" in learner.screen and "another read" not in learner.screen


def test_wrong_answer_explains_and_points_to_the_section(module):
    learner = Learner("maybe", "B", "B", "C", "D", "A")
    assert run_quiz(module, learner.read, learner.shown.append) == 4
    assert "Please type A, B, C or D." in learner.screen
    assert "The answer is A. Red" in learner.screen and "Reason 0." in learner.screen
    assert "Worth another read: Part 1" in learner.screen


def test_quiz_can_be_stopped(module):
    learner = Learner("A", "/stop")
    assert run_quiz(module, learner.read, learner.shown.append) is None


def test_chat_starts_quiz_when_asked_in_words(fake_claude, module):
    learner = Learner("", "test me please", "A", "B", "C", "D", "A", "/quit")
    chat(fake_claude(blank("quiz_request")).claude, module, learner.read, learner.shown.append)
    assert "5 out of 5" in learner.screen


def test_chat_survives_an_api_error(fake_claude, module, no_sleep):
    fake = fake_claude(*[error_reply(500)] * 3, SUPPORTED)
    learner = Learner("why?", "why?")
    chat(fake.claude, module, learner.read, learner.shown.append)
    assert "Sorry" in learner.screen and "The Moon tugs the water." in learner.screen
