"""Logging: short messages on screen, full detail in logs/learnforge.log."""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logging(log_dir: str | Path = "logs", verbose: bool = False) -> None:
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    screen = logging.StreamHandler(sys.stderr)
    screen.setLevel(logging.DEBUG if verbose else logging.INFO)
    screen.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))

    file = RotatingFileHandler(
        log_dir / "learnforge.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file.setLevel(logging.DEBUG)
    file.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))

    logging.basicConfig(level=logging.WARNING, handlers=[screen, file], force=True)
    logging.getLogger("learnforge").setLevel(logging.DEBUG)
    # INFO shows the SDK's "Retrying request" lines. DEBUG would log whole prompts.
    logging.getLogger("anthropic").setLevel(logging.INFO)
