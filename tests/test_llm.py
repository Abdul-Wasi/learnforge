import httpx2
import pytest
from pydantic import BaseModel, Field

from learnforge.config import Settings
from learnforge.costs import CostTracker, Step
from learnforge.errors import AgentError, ConfigError
from learnforge.llm import Claude

from .conftest import claude_reply, error_reply


class Answer(BaseModel):
    number: int = Field(ge=1, le=10)


def ask(fake):
    return fake.claude.ask("step", "system", [{"role": "user", "content": "hi"}], Answer, "low")


def test_returns_checked_answer_and_records_cost(fake_claude):
    fake = fake_claude({"number": 7})
    assert ask(fake).number == 7
    # 1000 input at $4/M + 500 output at $20/M
    assert fake.costs.total_usd == pytest.approx(0.014)
    assert fake.requests[0]["model"] == "claude-opus-5-5"


def test_rate_limit_waits_as_long_as_server_asks(fake_claude, no_sleep):
    fake = fake_claude(error_reply(429, {"retry-after": "7"}), {"number": 1})
    assert ask(fake).number == 1
    assert no_sleep == [7.0]


def test_server_error_and_dropped_connection_are_retried(fake_claude, no_sleep):
    fake = fake_claude(error_reply(529), httpx2.ConnectError("down"), {"number": 1})
    assert ask(fake).number == 1
    assert len(fake.requests) == 3


def test_gives_up_after_max_retries(fake_claude, no_sleep):
    fake = fake_claude(*[error_reply(429)] * 3)
    with pytest.raises(AgentError, match="rate limited"):
        ask(fake)
    assert len(fake.requests) == 3  # one try plus two retries


@pytest.mark.parametrize(
    "reply, message",
    [
        (error_reply(401), "ANTHROPIC_API_KEY"),
        (error_reply(404), "does not know the model"),
        (error_reply(400), "error 400"),
        (claude_reply("", stop_reason="refusal"), "declined"),
        (claude_reply('{"num', stop_reason="max_tokens"), "cut off"),
        (claude_reply(""), "empty"),
    ],
)
def test_permanent_problems_fail_at_once(fake_claude, reply, message):
    fake = fake_claude(reply)
    with pytest.raises(AgentError, match=message):
        ask(fake)
    assert len(fake.requests) == 1


def test_rule_breaking_answer_is_sent_back_with_the_reason(fake_claude):
    fake = fake_claude({"number": 99}, {"number": 9})
    assert ask(fake).number == 9
    retry = fake.requests[1]["messages"]
    assert [m["role"] for m in retry] == ["user", "assistant", "user"]
    assert "number" in retry[-1]["content"]
    assert len(fake.costs.steps) == 2  # the rejected answer was paid for too


def test_two_rule_breaking_answers_is_an_error(fake_claude):
    with pytest.raises(AgentError, match="still broke"):
        ask(fake_claude({"number": 99}, {"number": 98}))


def test_fallback_models_are_billed_separately(fake_claude):
    part = {"cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "input_tokens": 1000}
    usage = {
        "input_tokens": 1000,
        "output_tokens": 100,
        "iterations": [
            {**part, "type": "message", "model": "claude-opus-5-5", "output_tokens": 0},
            {**part, "type": "fallback_message", "model": "claude-opus-4-8", "output_tokens": 100},
        ],
    }
    fake = fake_claude(claude_reply({"number": 1}, model="claude-opus-4-8", usage=usage))
    ask(fake)
    assert fake.costs.total_usd == pytest.approx(0.004 + 0.005 + 0.0025)


def test_missing_key_stops_before_any_request():
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        Claude(Settings(), CostTracker())


def test_unknown_price_is_flagged_not_counted_as_free():
    costs = CostTracker()
    costs.add(Step("a", "mystery-model", 1.0, None))
    costs.add(Step("b", "claude-opus-5-5", 1.0, 0.5))
    assert costs.report()["has_unknown_price"] is True
    assert "unknown" in costs.table() and "0.5000+" in costs.table()
