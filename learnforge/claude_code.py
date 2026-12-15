"""Talks to Claude through the Claude Code program, using your Claude Pro or Max plan.

For personal use on your own computer. Claude Code does its own retries when Claude
is busy. It runs here with no tools, no plugins and none of your Claude Code settings,
so it can only answer the question.
"""

import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import anthropic

from .config import Settings
from .costs import CostTracker, Step
from .errors import AgentError, ConfigError
from .llm import REQUEST_TIMEOUT_SECONDS, CheckedClaude

log = logging.getLogger(__name__)


def _clean_environment() -> dict[str, str]:
    """Drop API keys and similar, so Claude Code can only use the plan login."""
    return {
        name: value
        for name, value in os.environ.items()
        if name == "CLAUDE_CONFIG_DIR" or not name.startswith(("ANTHROPIC", "CLAUDE"))
    }


def _as_prompt(messages: list[dict]) -> str:
    """Claude Code takes one prompt, so earlier turns are written out as a transcript."""
    *earlier, last = messages
    if not earlier:
        return last["content"]
    turns = "\n".join(f"<{m['role']}>\n{m['content']}\n</{m['role']}>" for m in earlier)
    return (
        f"<conversation_so_far>\n{turns}\n</conversation_so_far>\n\n"
        f"Reply to this new message:\n{last['content']}"
    )


class ClaudeCode(CheckedClaude):
    def __init__(self, settings: Settings, costs: CostTracker):
        super().__init__(settings, costs)
        self._program = shutil.which("claude") or ""
        if not self._program:
            raise ConfigError("Claude Code is not installed. See the README, or set CLAUDE_BACKEND=api.")
        if self._program.lower().endswith((".cmd", ".bat")):
            raise ConfigError("This needs the native Claude Code install. Run: claude install")
        self._check_login()

    def _run(self, arguments: list[str], prompt: str = "") -> str:
        # An empty folder, so no project files or CLAUDE.md are picked up.
        with tempfile.TemporaryDirectory() as folder:
            try:
                result = subprocess.run(
                    [self._program, *arguments],
                    input=prompt,
                    capture_output=True,
                    encoding="utf-8",
                    errors="replace",
                    env=_clean_environment(),
                    cwd=folder,
                    timeout=REQUEST_TIMEOUT_SECONDS,
                )
            except subprocess.TimeoutExpired as err:
                raise AgentError("Claude Code took too long to answer. Try again.") from err
        if result.stderr:
            log.debug("Claude Code: %s", result.stderr.strip())
        return result.stdout

    def _check_login(self) -> None:
        try:
            status = json.loads(self._run(["auth", "status"]))
        except ValueError:
            status = {}
        if not status.get("loggedIn") or status.get("authMethod") != "claude.ai":
            raise ConfigError(
                "Claude Code is not signed in with a Claude plan. Run `claude`, type /login, "
                "choose your Claude account, then try again."
            )

    def _send(self, step, system, messages, answer_type, effort) -> str:
        started = time.monotonic()
        with tempfile.TemporaryDirectory() as folder:
            system_file = Path(folder) / "system.txt"
            system_file.write_text(system, encoding="utf-8")
            output = self._run(
                [
                    "--print",
                    "--model", self.model,
                    "--effort", effort,
                    "--output-format", "json",
                    "--json-schema", json.dumps(anthropic.transform_schema(answer_type)),
                    "--system-prompt-file", str(system_file),
                    "--tools", "",
                    "--strict-mcp-config",
                    "--setting-sources", "",
                    "--no-session-persistence",
                ],
                _as_prompt(messages),
            )  # fmt: skip
        try:
            reply = json.loads(output)
        except ValueError as err:
            raise AgentError(f"{step}: Claude Code gave no readable answer. See the log.") from err

        usage = reply.get("usage") or {}
        seconds = time.monotonic() - started
        self.costs.add(
            Step(
                name=step,
                model=self.model,
                seconds=seconds,
                cost_usd=0.0,  # covered by the plan
                input_tokens=sum(
                    usage.get(name) or 0
                    for name in (
                        "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                    )
                ),
                output_tokens=usage.get("output_tokens") or 0,
            )
        )  # fmt: skip
        answer = reply.get("structured_output")
        if reply.get("is_error") or answer is None:
            reason = str(reply.get("result") or reply.get("subtype") or "no answer")[:300]
            raise AgentError(f"{step}: Claude Code could not answer: {reason}")
        log.info("%s: done in %.1fs", step, seconds)
        return json.dumps(answer, ensure_ascii=False)
