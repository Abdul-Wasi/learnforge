"""Settings, read from the .env file and nowhere else.

`dotenv_values` parses the file without touching the process environment, so a
key exported elsewhere on the machine is never picked up by accident.
"""

from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

from .errors import ConfigError


@dataclass(frozen=True)
class Settings:
    # repr=False keeps keys out of logs and stack traces.
    anthropic_api_key: str = field(default="", repr=False)
    elevenlabs_api_key: str = field(default="", repr=False)
    claude_backend: str = "api"
    anthropic_model: str = "claude-opus-5-5"
    anthropic_base_url: str = "https://api.anthropic.com"
    elevenlabs_base_url: str = "https://api.elevenlabs.io"
    elevenlabs_voice_id: str = "JBFqnCBsd6RMkjVDRZzb"
    elevenlabs_model: str = "eleven_multilingual_v2"
    max_retries: int = 5

    def require(self, *names: str) -> None:
        """Stop early, before any money is spent, if a needed key is absent."""
        missing = [name.upper() for name in names if not getattr(self, name)]
        if missing:
            raise ConfigError(
                f"Missing in .env: {', '.join(missing)}. "
                "Copy .env.example to .env and fill it in."
            )


def load_settings(path: str | Path = ".env") -> Settings:
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"No settings file at {path}. Copy .env.example to .env and fill it in.")

    # interpolate=False: "${NAME}" would otherwise be filled from the environment.
    raw = dotenv_values(path, interpolate=False, encoding="utf-8-sig")
    values = {
        name: raw[name.upper()].strip()
        for name in Settings.__dataclass_fields__
        if (raw.get(name.upper()) or "").strip()
    }
    if values.get("claude_backend", "api") not in ("api", "claude-code"):
        raise ConfigError("CLAUDE_BACKEND in .env must be api or claude-code.")
    if "max_retries" in values:
        try:
            values["max_retries"] = int(values["max_retries"])
        except ValueError:
            raise ConfigError("MAX_RETRIES in .env must be a whole number.") from None
        if not 0 <= values["max_retries"] <= 10:
            raise ConfigError("MAX_RETRIES in .env must be between 0 and 10.")
    return Settings(**values)
