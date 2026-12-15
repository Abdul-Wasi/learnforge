"""Write and read the module folder.

module.json is the source of truth. lesson.md and preview.html are made from it.
"""

import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from .costs import CostTracker
from .errors import ModuleError
from .models import Brief, Module
from .pipeline import Draft
from .preview import render_preview

MODULE_FILE = "module.json"
AUDIO_FILE = "summary.mp3"
LETTERS = "ABCD"


def slugify(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:60].rstrip("-") or "lesson"


def choose_folder(output_dir: str | Path, brief: Brief, overwrite: bool) -> Path:
    """Pick the folder before any money is spent, refusing to replace a finished module."""
    folder = Path(output_dir) / slugify(brief.topic)
    if (folder / MODULE_FILE).exists() and not overwrite:
        raise ModuleError(f"{folder} already holds a module. Add --force to replace it.")
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as err:
        raise ModuleError(f"Cannot create {folder}: {err.strerror}") from err
    return folder


def build_module(brief: Brief, draft: Draft, model: str) -> Module:
    return Module(
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        model=model,
        status="approved" if draft.approved else "needs_human_review",
        brief=brief,
        outline=draft.outline,
        lesson=draft.lesson,
        reviews=draft.reviews,
    )


def write_module(folder: Path, module: Module) -> None:
    # An MP3 from an earlier version would not match the new lesson.
    (folder / AUDIO_FILE).unlink(missing_ok=True)
    (folder / MODULE_FILE).write_text(module.model_dump_json(indent=2) + "\n", encoding="utf-8")
    (folder / "lesson.md").write_text(render_markdown(module), encoding="utf-8")
    write_preview(folder, module)


def write_preview(folder: Path, module: Module) -> None:
    audio = AUDIO_FILE if (folder / AUDIO_FILE).exists() else None
    (folder / "preview.html").write_text(render_preview(module, audio), encoding="utf-8")


def write_run_report(folder: Path, costs: CostTracker) -> None:
    text = json.dumps(costs.report(), indent=2)
    (folder / "run_report.json").write_text(text + "\n", encoding="utf-8")


def load_module(folder: str | Path) -> Module:
    path = Path(folder) / MODULE_FILE
    try:
        return Module.model_validate_json(path.read_text(encoding="utf-8"))
    except OSError as err:
        raise ModuleError(f"No module found at {path}.") from err
    except (ValidationError, UnicodeDecodeError) as err:
        raise ModuleError(f"{path} is damaged or from another version of LearnForge.") from err


def render_markdown(module: Module) -> str:
    lesson = module.lesson
    lines = [f"# {lesson.title}", ""]
    if module.status == "needs_human_review":
        lines += ["> **Needs human review.** This lesson did not pass the automatic review.", ""]
    lines += [f"*For: {module.brief.audience}*", "", "## What you will learn", ""]
    lines += [f"- {objective}" for objective in module.brief.objectives]
    for section in lesson.sections:
        lines += ["", f"## {section.heading}", "", section.body_markdown]

    task = lesson.practice_task
    lines += ["", f"## Practice: {task.title}", "", task.instructions, "", "You are done when:", ""]
    lines += [f"- {item}" for item in task.success_criteria]

    lines += ["", "## Quiz"]
    for number, question in enumerate(lesson.mcqs, 1):
        lines += ["", f"**{number}. {question.question}**", ""]
        lines += [f"- {LETTERS[i]}. {option}" for i, option in enumerate(question.options)]

    lines += ["", "## Quiz answers", ""]
    lines += [
        f"{number}. **{LETTERS[q.correct_index]}.** {q.rationale}"
        for number, q in enumerate(lesson.mcqs, 1)
    ]
    lines += ["", "## Audio summary script", "", lesson.audio_summary]
    return "\n".join(lines) + "\n"
