"""The three agents: planner, writer and reviewer. Plus a helper that drafts briefs.

Each is one focused instruction to Claude plus the data it needs. None of them
decides what happens next; pipeline.py does that.
"""

import json

from .llm import CheckedClaude
from .models import Brief, Lesson, Outline, Review

BRIEF_DRAFTER = """\
You draft a learning brief from a short request. A person will check and edit it before any lesson
is written.

- topic: a clear lesson title, narrow enough for one lesson of 600 to 900 words.
- audience: under 30 words on who they are and what they already know. Keep what the request says.
  Where it says nothing, choose the most likely audience and describe it plainly, so a wrong guess is
  easy to spot.
- objectives: exactly three. Each says one thing the learner will be able to do, starts with a verb
  you could check, such as name, explain, calculate or make, and builds on the one before. Avoid
  "understand" and "know".
- max_reading_grade: the highest US school grade that is comfortable for this audience.
- min_reading_grade: for adults, three below the maximum, so the lesson does not talk down to them.
  For children, null.
"""

PLANNER = """\
You plan short lessons. Turn the learning brief into an outline of 3 to 6 sections.

- Link every section to the objectives it teaches, and cover all three objectives.
- Order the sections so each builds on the one before.
- Give 2 to 4 key points per section: the facts or steps to teach, not topic names.
- Set max_reading_grade to the highest US school grade that is comfortable for the audience.
"""

WRITER = """\
You write clear, accurate lessons for the audience in the brief. Follow the outline.

Lesson: 600 to 900 words in total. Keep to the outline's sections and objective links. Use
Markdown in body_markdown, but no headings and no raw HTML. Define new terms when they first
appear. Use concrete examples. If a fact is uncertain or disputed, say so or leave it out.

Reading level: the lesson must score within the given US school grades on Flesch-Kincaid. Short
sentences and everyday words lower the score. If there is a minimum, reach it by joining related
short sentences and explaining the reasons behind things, never by padding or harder words.

audio_summary: 120 to 180 words of plain spoken English that stand alone when heard. No Markdown,
symbols or abbreviations that a voice would stumble on.

mcqs: exactly 5 questions, with at least one per objective. Each must be answerable from the lesson
alone and have exactly one right option out of 4. Wrong options should reflect real mistakes
learners make. Spread the right answer across positions. The rationale says why the right option is
right and what is wrong with the most tempting other one; refer to options by their content, never
by letter or number.

practice_task: one hands-on task for 10 to 20 minutes, with success criteria the learner can check
alone.
"""

REVIEWER = """\
You review a lesson before learners see it. You did not write it. Judge what is on the page, not
what the writer probably meant.

Check that:
1. Each objective is really taught: a learner could do what it says after reading. A passing mention
   is not coverage. Quote or point to the evidence.
2. The reading level suits the audience. You are given a measured Flesch-Kincaid grade and the target.
   Also judge unexplained terms and assumed knowledge, which the measurement cannot see.
3. The facts are right.
4. Each question has exactly one right option, the marked one, and can be answered from the lesson.
5. The numbers agree. Work through every number in order and redo each calculation. When the learner
   is told to change a value, carry the new value forward and check every later statement against it.

Verdict is "fail" if any check fails, otherwise "pass". Do not fail a lesson over taste. For each
problem, write one fix naming the place and the change needed. Leave fixes empty on a pass.
"""


def _as_json(model) -> str:
    return json.dumps(model.model_dump(), ensure_ascii=False, indent=1)


def _brief_text(brief: Brief) -> str:
    objectives = "\n".join(f"{oid}: {text}" for oid, text in brief.numbered_objectives().items())
    return f"Topic: {brief.topic}\nAudience: {brief.audience}\nObjectives:\n{objectives}"


def _grade_text(minimum: int | None, maximum: int) -> str:
    return f"at most {maximum}" if minimum is None else f"{minimum} to {maximum}"


def _user(text: str) -> list[dict]:
    return [{"role": "user", "content": text}]


def draft_brief(claude: CheckedClaude, request: str) -> Brief:
    return claude.ask("Brief draft", BRIEF_DRAFTER, _user(request), Brief, effort="low")


def plan(claude: CheckedClaude, brief: Brief) -> Outline:
    outline = claude.ask("Planner", PLANNER, _user(_brief_text(brief)), Outline, effort="medium")
    if brief.max_reading_grade is not None:
        outline.max_reading_grade = brief.max_reading_grade
    elif brief.min_reading_grade is not None:
        outline.max_reading_grade = max(outline.max_reading_grade, brief.min_reading_grade)
    return outline


def write(
    claude: CheckedClaude,
    brief: Brief,
    outline: Outline,
    draft: Lesson | None = None,
    fixes: list[str] | None = None,
) -> Lesson:
    prompt = (
        f"{_brief_text(brief)}\n\n"
        f"Reading grade: {_grade_text(brief.min_reading_grade, outline.max_reading_grade)}\n\n"
        f"<outline>\n{_as_json(outline)}\n</outline>"
    )
    if draft is None:
        return claude.ask("Writer", WRITER, _user(prompt), Lesson, effort="medium")

    fix_list = "\n".join(f"- {fix}" for fix in fixes or [])
    prompt += (
        f"\n\n<draft>\n{_as_json(draft)}\n</draft>\n\n"
        f"The reviewer asked for these fixes:\n{fix_list}\n\n"
        "Return the complete corrected lesson. Make every fix and leave the rest as it is."
    )
    return claude.ask("Writer (revision)", WRITER, _user(prompt), Lesson, effort="medium")


def review(
    claude: CheckedClaude, brief: Brief, lesson: Lesson, measured_grade: float, max_grade: int
) -> Review:
    prompt = (
        f"{_brief_text(brief)}\n\n"
        f"Measured reading grade: {measured_grade}. "
        f"Target: {_grade_text(brief.min_reading_grade, max_grade)}.\n\n"
        f"<lesson>\n{_as_json(lesson)}\n</lesson>"
    )
    return claude.ask("Reviewer", REVIEWER, _user(prompt), Review, effort="high")
