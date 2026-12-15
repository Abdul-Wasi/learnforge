import logging
from pathlib import Path

import pytest

from learnforge.brief import load_brief
from learnforge.config import load_settings
from learnforge.errors import BriefError, ConfigError
from learnforge.log import setup_logging

GOOD = """
topic: Tides
audience: Curious adults
objectives: [Define a tide, Explain the Moon's pull, Read a tide table]
"""


def write(tmp_path, text, name="brief.yaml"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_keys_come_from_env_file_only(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-the-machine")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "from-the-machine")
    env = write(tmp_path, "ANTHROPIC_API_KEY=from-file\nELEVENLABS_API_KEY=${ANTHROPIC_API_KEY}\n", ".env")
    settings = load_settings(env)
    assert settings.anthropic_api_key == "from-file"
    assert "from-the-machine" not in settings.elevenlabs_api_key


def test_missing_key_is_named(tmp_path):
    settings = load_settings(write(tmp_path, "ANTHROPIC_API_KEY=x\nELEVENLABS_API_KEY=\n", ".env"))
    settings.require("anthropic_api_key")
    with pytest.raises(ConfigError, match="ELEVENLABS_API_KEY"):
        settings.require("anthropic_api_key", "elevenlabs_api_key")


def test_missing_env_file(tmp_path):
    with pytest.raises(ConfigError, match=".env.example"):
        load_settings(tmp_path / ".env")


@pytest.mark.parametrize("value", ["lots", "-1", "99"])
def test_bad_max_retries(tmp_path, value):
    with pytest.raises(ConfigError, match="MAX_RETRIES"):
        load_settings(write(tmp_path, f"MAX_RETRIES={value}\n", ".env"))


def test_keys_are_hidden_when_settings_are_printed(tmp_path):
    assert "s3cret" not in repr(load_settings(write(tmp_path, "ANTHROPIC_API_KEY=s3cret\n", ".env")))


def test_good_brief_numbers_objectives(tmp_path):
    brief = load_brief(write(tmp_path, GOOD))
    assert brief.numbered_objectives() == {
        "O1": "Define a tide", "O2": "Explain the Moon's pull", "O3": "Read a tide table",
    }


def test_example_brief_is_valid():
    load_brief(Path(__file__).parent.parent / "briefs" / "example.yaml")


@pytest.mark.parametrize(
    "text, message",
    [
        ("topic: Tides\naudience: Adults\nobjectives: [One thing, Two things]", "objectives"),
        ("topic: Tides\naudience: Adults\nobjectives: [Same thing, same thing, Other]", "different"),
        ("audience: Adults\nobjectives: [One thing, Two things, Three things]", "topic"),
        (GOOD + "colour: blue", "colour"),
        ("- just\n- a list", "must contain"),
        ("topic: [unclosed", "not valid YAML"),
        ("", "must contain"),
    ],
)
def test_bad_briefs_explain_themselves(tmp_path, text, message):
    with pytest.raises(BriefError, match=message):
        load_brief(write(tmp_path, text))


def test_missing_brief(tmp_path):
    with pytest.raises(BriefError, match="Cannot read"):
        load_brief(tmp_path / "nope.yaml")


def test_log_file_is_written(tmp_path):
    setup_logging(tmp_path)
    logging.getLogger("learnforge.test").info("hello log")
    assert "hello log" in (tmp_path / "learnforge.log").read_text(encoding="utf-8")
    logging.basicConfig(force=True)  # release the file
