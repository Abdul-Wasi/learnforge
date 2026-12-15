"""Plan, write, then review and revise at most twice."""

import logging
from dataclasses import dataclass

from . import agents
from .llm import CheckedClaude
from .models import Brief, Lesson, Outline, Review, ReviewRecord
from .readability import grade_level

log = logging.getLogger(__name__)

MAX_REVISIONS = 2
# The grade formula is only good to about one grade, so allow that much over or under.
GRADE_TOLERANCE = 1.0


@dataclass
class Draft:
    outline: Outline
    lesson: Lesson
    reviews: list[ReviewRecord]

    @property
    def approved(self) -> bool:
        return self.reviews[-1].passed


def lesson_text(lesson: Lesson) -> str:
    return "\n\n".join(section.body_markdown for section in lesson.sections)


def decide(
    review: Review, round_number: int, measured: float, limit: int, floor: int | None = None
) -> ReviewRecord:
    """Combine Claude's review with our own checks. Every one of them must pass."""
    fixes = list(review.fixes)
    too_hard = measured > limit + GRADE_TOLERANCE
    too_easy = floor is not None and measured < floor - GRADE_TOLERANCE
    uncovered = [check for check in review.objective_checks if not check.covered]
    passed = (
        review.verdict == "pass"
        and review.reading_level_ok
        and not too_hard
        and not too_easy
        and not uncovered
    )

    if too_hard:
        fixes.append(
            f"The lesson reads at grade {measured}; the limit is {limit}. "
            "Shorten sentences and swap long words for everyday ones."
        )
    if too_easy:
        fixes.append(
            f"The lesson reads at grade {measured}; aim for {floor} to {limit}. Join related short "
            "sentences and explain the reasons behind things. Do not pad or use harder words."
        )
    if not passed and not fixes:
        fixes = [f"Teach {c.objective_id} properly: {c.evidence}" for c in uncovered] or [
            "The reviewer failed the lesson without saying why. Recheck that it teaches every "
            "objective, suits the audience and has one right option per question."
        ]
    return ReviewRecord(
        round=round_number,
        passed=passed,
        measured_grade=measured,
        min_reading_grade=floor,
        max_reading_grade=limit,
        objective_checks=review.objective_checks,
        fixes=[] if passed else fixes,
    )


def create_lesson(claude: CheckedClaude, brief: Brief) -> Draft:
    log.info("Planning the lesson: %s", brief.topic)
    outline = agents.plan(claude, brief)
    limit = outline.max_reading_grade

    log.info("Writing the lesson (%d sections, grade %d limit)", len(outline.sections), limit)
    lesson = agents.write(claude, brief, outline)
    reviews: list[ReviewRecord] = []

    while True:
        measured = grade_level(lesson_text(lesson))
        review = agents.review(claude, brief, lesson, measured, limit)
        record = decide(review, len(reviews) + 1, measured, limit, brief.min_reading_grade)
        reviews.append(record)
        log.info(
            "Review %d: %s (reads at grade %.1f)",
            record.round, "pass" if record.passed else "fail", measured,
        )
        for fix in record.fixes:
            log.info("  fix: %s", fix)

        if record.passed or len(reviews) > MAX_REVISIONS:
            break
        log.info("Revision %d of %d", len(reviews), MAX_REVISIONS)
        lesson = agents.write(claude, brief, outline, lesson, record.fixes)

    if not reviews[-1].passed:
        log.warning("Still failing after %d revisions: needs human review", MAX_REVISIONS)
    return Draft(outline, lesson, reviews)
