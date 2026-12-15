"""Load and check the YAML learning brief."""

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
