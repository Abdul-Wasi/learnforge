"""Load, check and save YAML learning briefs."""

from pathlib import Path

import yaml
from pydantic import ValidationError

from .errors import BriefError
from .models import Brief


def load_brief(path: str | Path) -> Brief:
    path = Path(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except OSError as err:
        raise BriefError(f"Cannot read the brief at {path}: {err.strerror}") from err
    except UnicodeDecodeError as err:
        raise BriefError(f"{path} is not saved as UTF-8 text.") from err
    except yaml.YAMLError as err:
        raise BriefError(f"{path} is not valid YAML: {err}") from err

    if not isinstance(data, dict):
        raise BriefError(f"{path} must contain topic, audience and objectives.")
    try:
        return Brief.model_validate(data)
    except ValidationError as err:
        problems = "\n".join(
            f"  - {'.'.join(map(str, e['loc'])) or 'brief'}: {e['msg']}" for e in err.errors()
        )
        raise BriefError(f"Please fix the brief at {path}:\n{problems}") from err


def brief_to_yaml(brief: Brief) -> str:
    return "# Drafted by AI. Check every line before you build the lesson.\n" + yaml.safe_dump(
        brief.model_dump(exclude_none=True), sort_keys=False, allow_unicode=True, width=1000
    )


def check_is_new(path: Path) -> None:
    if path.exists():
        raise BriefError(
            f"{path} already exists, and LearnForge never replaces a brief. "
            "Choose another name with --out."
        )


def save_new_brief(path: Path, brief: Brief) -> str:
    """Save a brief and return its text. Never replaces a file, even one made a moment ago."""
    text = brief_to_yaml(brief)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as file:
            file.write(text)
    except FileExistsError:
        check_is_new(path)
        raise
    except OSError as err:
        raise BriefError(f"Cannot save the brief at {path}: {err.strerror}") from err
    return text
