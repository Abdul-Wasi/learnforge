import json
import subprocess

import pytest
from pydantic import BaseModel, Field

from learnforge.claude_code import ClaudeCode
from learnforge.config import load_settings
from learnforge.costs import CostTracker
from learnforge.errors import AgentError, ConfigError

from .conftest import error_reply

PLAN = {"loggedIn": True, "authMethod": "claude.ai"}


class Answer(BaseModel):
    number: int = Field(ge=1, le=10)


def answer(number):
    usage = {"input_tokens": 2, "cache_creation_input_tokens": 98, "output_tokens": 5}
    return {"is_error": False, "structured_output": {"number": number}, "usage": usage}


@pytest.fixture
def program(monkeypatch, settings):
    """Stands in for the installed `claude` program."""

    def build(*replies, login=PLAN, path="claude.exe"):
        calls, queue = [], [login, *replies]

        def run(command, **kwargs):
            calls.append((command, kwargs))
            reply = queue.pop(0)
            if isinstance(reply, Exception):
                raise reply
            text = reply if isinstance(reply, str) else json.dumps(reply)
            return subprocess.CompletedProcess(command, 0, text, "")

        monkeypatch.setattr("shutil.which", lambda name: path)
        monkeypatch.setattr("subprocess.run", run)
        claude = ClaudeCode(settings, CostTracker())
        claude.calls = calls
        return claude

    return build


def ask(claude, *messages):
    turns = [{"role": r, "content": c} for r, c in messages or [("user", "hi")]]
    return claude.ask("step", "system", turns, Answer, "low")


def test_answer_is_checked_and_costs_nothing(program):
    claude = program(answer(7))
    assert ask(claude).number == 7
    step = claude.costs.steps[0]
    assert (step.cost_usd, step.input_tokens, step.output_tokens) == (0.0, 100, 5)
    command = claude.calls[1][0]
    assert command[command.index("--tools") + 1] == ""


def test_api_keys_are_never_passed_on(program, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "would-be-billed")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://elsewhere")
    claude = program(answer(1))
    ask(claude)
    for _, kwargs in claude.calls:
        assert not [name for name in kwargs["env"] if name.startswith("ANTHROPIC")]


def test_rule_breaking_answer_is_retried_with_the_history(program):
    claude = program(answer(99), answer(9))
    assert ask(claude).number == 9
    prompt = claude.calls[2][1]["input"]
    assert "<conversation_so_far>" in prompt and "99" in prompt and "broke these rules" in prompt


@pytest.mark.parametrize("login", [{"loggedIn": False}, {"loggedIn": True, "authMethod": "api_key"}, "junk"])
def test_must_be_signed_in_with_a_plan(program, login):
    with pytest.raises(ConfigError, match="/login"):
        program(login=login)


def test_not_installed(program):
    with pytest.raises(ConfigError, match="not installed"):
        program(path=None)


@pytest.mark.parametrize(
    "reply, message",
    [
        ({"is_error": True, "result": "You've hit your limit"}, "hit your limit"),
        ({"is_error": False, "result": "chat"}, "could not answer"),
        ("not json", "no readable answer"),
        (subprocess.TimeoutExpired("claude", 600), "too long"),
    ],
)
def test_failures_are_explained(program, reply, message):
    with pytest.raises(AgentError, match=message):
        ask(program(reply))


def test_unknown_backend_is_rejected(tmp_path):
    (tmp_path / ".env").write_text("CLAUDE_BACKEND=magic\n")
    with pytest.raises(ConfigError, match="CLAUDE_BACKEND"):
        load_settings(tmp_path / ".env")


def test_empty_api_balance_points_to_the_plan_option(fake_claude):
    reply = error_reply(400)
    body = json.loads(reply.content)
    body["error"]["message"] = "Your credit balance is too low"
    import httpx2

    with pytest.raises(AgentError, match="CLAUDE_BACKEND=claude-code"):
        ask(fake_claude(httpx2.Response(400, json=body)).claude)
