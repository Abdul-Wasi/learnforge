"""The shape of every piece of data that moves through LearnForge.

Claude is asked to fill in Outline, Lesson and Review. The validators catch
answers that have the right fields but break a rule, such as four MCQs.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ObjectiveId = Literal["O1", "O2", "O3"]
OBJECTIVE_IDS: tuple[str, ...] = ("O1", "O2", "O3")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _missing_objectives(items) -> list[str]:
    covered = {oid for item in items for oid in item.objective_ids}
    return [oid for oid in OBJECTIVE_IDS if oid not in covered]


# --- Input -----------------------------------------------------------------


class Brief(Strict):
    topic: str = Field(min_length=3, max_length=200)
    audience: str = Field(min_length=3, max_length=300)
    objectives: list[str] = Field(min_length=3, max_length=3)
    min_reading_grade: int | None = Field(default=None, ge=1, le=18)
    max_reading_grade: int | None = Field(default=None, ge=1, le=18)

    @field_validator("objectives")
    @classmethod
    def _objectives_are_real(cls, value: list[str]) -> list[str]:
        if any(len(item) < 5 for item in value):
            raise ValueError("each objective needs at least 5 characters")
        if len({item.casefold() for item in value}) != 3:
            raise ValueError("the three objectives must be different")
        return value

    @model_validator(mode="after")
    def _grades_in_order(self):
        low, high = self.min_reading_grade, self.max_reading_grade
        if low is not None and high is not None and low > high:
            raise ValueError("min_reading_grade cannot be above max_reading_grade")
        return self

    def numbered_objectives(self) -> dict[str, str]:
        return dict(zip(OBJECTIVE_IDS, self.objectives))


# --- Planner ---------------------------------------------------------------


class OutlineSection(Strict):
    heading: str = Field(min_length=1)
    objective_ids: list[ObjectiveId] = Field(min_length=1)
    key_points: list[str] = Field(min_length=1)


class Outline(Strict):
    title: str = Field(min_length=1)
    max_reading_grade: int = Field(
        ge=1, le=18, description="Highest US school grade the lesson should read at"
    )
    sections: list[OutlineSection] = Field(min_length=3, max_length=6)

    @model_validator(mode="after")
    def _covers_objectives(self):
        if missing := _missing_objectives(self.sections):
            raise ValueError(f"no section covers {', '.join(missing)}")
        return self


# --- Writer ----------------------------------------------------------------


class LessonSection(Strict):
    heading: str = Field(min_length=1)
    objective_ids: list[ObjectiveId] = Field(min_length=1)
    body_markdown: str = Field(min_length=1)


class MCQ(Strict):
    question: str = Field(min_length=1)
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3, description="0 for the first option, 3 for the last")
    rationale: str = Field(min_length=1, description="Why the correct option is right")
    objective_id: ObjectiveId

    @field_validator("options")
    @classmethod
    def _options_differ(cls, value: list[str]) -> list[str]:
        if len({item.casefold() for item in value}) != 4:
            raise ValueError("the four options must be different")
        return value


class PracticeTask(Strict):
    title: str = Field(min_length=1)
    instructions: str = Field(min_length=1)
    success_criteria: list[str] = Field(min_length=1)


class Lesson(Strict):
    title: str = Field(min_length=1)
    sections: list[LessonSection] = Field(min_length=3, max_length=6)
    audio_summary: str = Field(
        min_length=1, max_length=2500, description="Plain spoken text, no Markdown"
    )
    mcqs: list[MCQ] = Field(min_length=5, max_length=5)
    practice_task: PracticeTask

    @model_validator(mode="after")
    def _covers_objectives(self):
        if missing := _missing_objectives(self.sections):
            raise ValueError(f"no lesson section covers {', '.join(missing)}")
        untested = [o for o in OBJECTIVE_IDS if o not in {q.objective_id for q in self.mcqs}]
        if untested:
            raise ValueError(f"no question tests {', '.join(untested)}")
        return self


# --- Reviewer --------------------------------------------------------------


class ObjectiveCheck(Strict):
    objective_id: ObjectiveId
    covered: bool
    evidence: str = Field(description="Where the lesson teaches it, or what is missing")


class Review(Strict):
    """What Claude says about a draft."""

    objective_checks: list[ObjectiveCheck] = Field(min_length=3, max_length=3)
    reading_level_ok: bool
    verdict: Literal["pass", "fail"]
    fixes: list[str] = Field(description="Specific changes to make; empty on a pass")

    @model_validator(mode="after")
    def _checks_each_objective(self):
        if {check.objective_id for check in self.objective_checks} != set(OBJECTIVE_IDS):
            raise ValueError("objective_checks must contain O1, O2 and O3 once each")
        return self


class ReviewRecord(Strict):
    """The final decision on a draft: Claude's review plus LearnForge's own checks."""

    round: int
    passed: bool
    measured_grade: float
    min_reading_grade: int | None = None
    max_reading_grade: int
    objective_checks: list[ObjectiveCheck]
    fixes: list[str]


# --- Output ----------------------------------------------------------------


class Module(Strict):
    """Everything in module.json. Other tools can load this one file."""

    schema_version: Literal[1] = 1
    created_at: str
    model: str
    status: Literal["approved", "needs_human_review"]
    brief: Brief
    outline: Outline
    lesson: Lesson
    reviews: list[ReviewRecord]
