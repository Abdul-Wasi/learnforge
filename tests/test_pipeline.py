import copy

import pytest
from pydantic import ValidationError

from learnforge.models import Brief, Lesson, Outline, Review
from learnforge.pipeline import create_lesson, decide
from learnforge.readability import count_syllables, grade_level

HARD = (
    "Gravitational interactions between astronomical bodies systematically generate periodic "
    "oscillations throughout interconnected oceanographic environments, necessitating "
    "comprehensive observational methodologies."
)


def steps(fake):
    return [step.name for step in fake.costs.steps]


def test_passes_first_time(fake_claude, brief, outline_json, lesson_json, review_json):
    fake = fake_claude(outline_json, lesson_json, review_json())
    draft = create_lesson(fake.claude, brief)
    assert draft.approved
    assert steps(fake) == ["Planner", "Writer", "Reviewer"]


def test_fixes_reach_the_writer_then_pass(fake_claude, brief, outline_json, lesson_json, review_json):
    revised = {**lesson_json, "title": "Better title"}
    fake = fake_claude(
        outline_json, lesson_json, review_json("fail", fixes=["Explain spring tides"]),
        revised, review_json(),
    )
    draft = create_lesson(fake.claude, brief)
    assert draft.approved and draft.lesson.title == "Better title"
    revision_prompt = fake.requests[3]["messages"][0]["content"]
    assert "Explain spring tides" in revision_prompt and "<draft>" in revision_prompt


def test_stops_after_two_revisions(fake_claude, brief, outline_json, lesson_json, review_json):
    fail = review_json("fail", fixes=["Still wrong"])
    fake = fake_claude(outline_json, lesson_json, fail, lesson_json, fail, lesson_json, fail)
    draft = create_lesson(fake.claude, brief)
    assert not draft.approved
    assert steps(fake).count("Writer (revision)") == 2
    assert steps(fake).count("Reviewer") == 3


def test_measured_grade_overrules_a_pass(fake_claude, brief, outline_json, lesson_json, review_json):
    hard = copy.deepcopy(lesson_json)
    for section in hard["sections"]:
        section["body_markdown"] = HARD
    fake = fake_claude(outline_json, hard, review_json(), lesson_json, review_json())
    draft = create_lesson(fake.claude, brief)
    assert [r.passed for r in draft.reviews] == [False, True]
    assert "limit is 8" in draft.reviews[0].fixes[0]


def test_brief_grade_beats_planner_grade(fake_claude, brief, outline_json, lesson_json, review_json):
    outline_json["max_reading_grade"] = 16
    draft = create_lesson(fake_claude(outline_json, lesson_json, review_json()).claude, brief)
    assert draft.outline.max_reading_grade == 8


@pytest.mark.parametrize(
    "kwargs",
    [
        {"verdict": "fail"},
        {"covered": (True, False, True)},
        {"reading_ok": False},
    ],
)
def test_any_single_failure_fails_and_always_gives_a_fix(review_json, kwargs):
    record = decide(Review(**review_json(**kwargs)), 1, 5.0, 8)
    assert not record.passed and record.fixes


def test_too_easy_fails_only_when_the_brief_sets_a_minimum(review_json):
    review = Review(**review_json())
    assert decide(review, 1, 2.5, 8).passed
    record = decide(review, 1, 2.5, 8, floor=5)
    assert not record.passed and "aim for 5 to 8" in record.fixes[0]
    assert decide(review, 1, 4.2, 8, floor=5).passed  # within one grade is close enough


def test_minimum_grade_reaches_writer_and_reviewer(
    fake_claude, brief, outline_json, lesson_json, review_json
):
    gentle = brief.model_copy(update={"min_reading_grade": 1})
    fake = fake_claude(outline_json, lesson_json, review_json())
    create_lesson(fake.claude, gentle)
    assert "1 to 8" in fake.requests[1]["messages"][0]["content"]
    assert "1 to 8" in fake.requests[2]["messages"][0]["content"]


def test_minimum_grade_cannot_be_above_the_maximum(brief):
    with pytest.raises(ValidationError, match="cannot be above"):
        Brief(**{**brief.model_dump(), "min_reading_grade": 9})


def test_outline_must_cover_every_objective(outline_json):
    outline_json["sections"][2]["objective_ids"] = ["O1"]
    with pytest.raises(ValidationError, match="no section covers O3"):
        Outline(**outline_json)


def test_lesson_needs_five_questions_covering_every_objective(lesson_json):
    with pytest.raises(ValidationError, match="mcqs"):
        Lesson(**{**lesson_json, "mcqs": lesson_json["mcqs"][:4]})
    for question in lesson_json["mcqs"]:
        question["objective_id"] = "O1"
    with pytest.raises(ValidationError, match="no question tests O2, O3"):
        Lesson(**lesson_json)


def test_review_must_check_three_different_objectives(review_json):
    data = review_json()
    data["objective_checks"][2]["objective_id"] = "O1"
    with pytest.raises(ValidationError, match="once each"):
        Review(**data)


@pytest.mark.parametrize(
    "word, count", [("cat", 1), ("water", 2), ("table", 2), ("make", 1), ("jumped", 1), ("wanted", 2), ("photosynthesis", 5)]
)
def test_syllables(word, count):
    assert count_syllables(word) == count


def test_grade_level_orders_easy_before_hard():
    assert grade_level("The cat sat. The dog ran. We all had fun.") < 2
    assert grade_level(HARD) > 16


def test_grade_level_ignores_markdown_furniture():
    plain = "The sea goes up. The sea goes down."
    marked = (
        "# Extraordinarily complicated heading\n\nThe **sea** goes up. "
        "The [sea](https://example.com/incomprehensible) goes down.\n\n"
        "```\ninternationalization = True\n```\n\n| Characteristics |\n|---|"
    )
    assert grade_level(marked) == grade_level(plain)
    assert grade_level("") == 0.0


def test_list_items_count_as_separate_sentences():
    assert grade_level("- The sea goes up\n- The sea goes down") == grade_level(
        "The sea goes up. The sea goes down."
    )
