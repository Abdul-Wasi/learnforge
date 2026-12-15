"""Talks to Claude through the Anthropic API, and checks every answer.

Network retries belong to the Anthropic SDK: it retries rate limits (429),
overloads, server errors and dropped connections, and waits as long as the
server's `retry-after` header asks. This file adds one more kind of retry: if an
answer breaks one of our data rules, Claude is told what was wrong and asked again.
"""

import json
import logging
import time
from typing import TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from .config import Settings
from .costs import CostTracker, Step, claude_cost
from .errors import AgentError

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

# Covers thinking plus the answer. Larger values would require streaming, which
# the SDK cannot retry once a response has started.
MAX_TOKENS = 16_000
REQUEST_TIMEOUT_SECONDS = 600
ANSWER_ATTEMPTS = 2


class CheckedClaude:
    """Asks for an answer and checks it. Subclasses supply `_send`, the way to reach Claude."""

    def __init__(self, settings: Settings, costs: CostTracker):
        self.model = settings.anthropic_model
        self.costs = costs

    def ask(
        self, step: str, system: str, messages: list[dict], answer_type: type[T], effort: str
    ) -> T:
        """Send a conversation and return the answer as a checked `answer_type`."""
        messages = list(messages)
        for attempt in range(1, ANSWER_ATTEMPTS + 1):
            text = self._send(step, system, messages, answer_type, effort)
            try:
                return answer_type.model_validate_json(text)
            except ValidationError as err:
                problems = "; ".join(
                    f"{'.'.join(map(str, e['loc'])) or 'answer'}: {e['msg']}" for e in err.errors()
                )
                log.warning("%s: answer %d broke a rule (%s)", step, attempt, problems)
                messages += [
                    {"role": "assistant", "content": text},
                    {
                        "role": "user",
                        "content": f"That answer broke these rules: {problems}. "
                        "Send the full corrected answer.",
                    },
                ]
        raise AgentError(f"{step}: Claude's answer still broke the rules: {problems}")

    def _send(self, step, system, messages, answer_type, effort) -> str:
        raise NotImplementedError


class Claude(CheckedClaude):
    """Claude through the Anthropic API, paid for with API credit."""

    def __init__(self, settings: Settings, costs: CostTracker, http_client=None):
        super().__init__(settings, costs)
        settings.require("anthropic_api_key")
        self._client = anthropic.Anthropic(
            api_key=settings.anthropic_api_key,
            base_url=settings.anthropic_base_url,
            max_retries=settings.max_retries,
            timeout=REQUEST_TIMEOUT_SECONDS,
            http_client=http_client,
        )

    def _send(self, step, system, messages, answer_type, effort) -> str:
        started = time.monotonic()
        try:
            response = self._client.beta.messages.create(
                model=self.model,
                max_tokens=MAX_TOKENS,
                # Caching pays off when the tutor re-sends the same lesson every turn.
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=messages,
                output_config={
                    "effort": effort,
                    "format": {
                        "type": "json_schema",
                        "schema": anthropic.transform_schema(answer_type),
                    },
                },
                # If a safety filter wrongly declines, the API retries on another model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.AuthenticationError as err:
            raise AgentError("Anthropic rejected the key. Check ANTHROPIC_API_KEY in .env.") from err
        except anthropic.PermissionDeniedError as err:
            raise AgentError(f"This Anthropic key is not allowed to do that: {err.message}") from err
        except anthropic.NotFoundError as err:
            raise AgentError(f"Anthropic does not know the model '{self.model}'.") from err
        except anthropic.RateLimitError as err:
            raise AgentError(
                f"{step}: still rate limited after all retries. Wait a few minutes and try again."
            ) from err
        except anthropic.APIStatusError as err:
            if "credit balance" in err.message:
                raise AgentError(
                    "Your Anthropic API account has no credit. Either buy some, or use your Claude "
                    "Pro or Max plan: set CLAUDE_BACKEND=claude-code in .env (see README)."
                ) from err
            raise AgentError(f"{step}: Anthropic error {err.status_code}: {err.message}") from err
        except anthropic.APIConnectionError as err:
            raise AgentError(f"{step}: could not reach Anthropic. Check your connection.") from err

        self._record(step, response, time.monotonic() - started)

        if response.stop_reason == "refusal":
            raise AgentError(f"{step}: Claude declined this request. Try rewording the brief.")
        if response.stop_reason == "max_tokens":
            raise AgentError(f"{step}: the answer was too long and got cut off. Narrow the topic.")
        text = "".join(block.text for block in response.content if block.type == "text")
        if not text:
            raise AgentError(f"{step}: Claude sent an empty answer.")
        return text

    def _record(self, step: str, response, seconds: float) -> None:
        # With a fallback, each model that ran is listed and billed separately.
        parts = [
            (getattr(part, "model", None) or response.model, part)
            for part in response.usage.iterations or []
        ] or [(response.model, response.usage)]
        costs = [claude_cost(model, usage) for model, usage in parts]
        usage = response.usage
        self.costs.add(
            Step(
                name=step,
                model=response.model,
                seconds=seconds,
                cost_usd=None if None in costs else sum(costs),
                input_tokens=usage.input_tokens
                + (usage.cache_creation_input_tokens or 0)
                + (usage.cache_read_input_tokens or 0),
                output_tokens=usage.output_tokens,
            )
        )
        log.info("%s: done in %.1fs", step, seconds)
        log.debug("%s: request %s usage %s", step, response._request_id, json.dumps(usage.to_dict()))
