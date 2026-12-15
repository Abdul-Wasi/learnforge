"""Fakes shared by the tests. Nothing here can reach the internet or spend money."""

import json

import httpx2
import pytest

from learnforge.config import Settings
from learnforge.costs import CostTracker
from learnforge.llm import Claude
from learnforge.models import Brief


@pytest.fixture
def brief():
    return Brief(
        topic="Tides",
        audience="Curious 12-year-olds",
        objectives=["Define a tide", "Explain the Moon's pull", "Read a tide table"],
        max_reading_grade=8,
    )


@pytest.fixture
def settings():
    return Settings(anthropic_api_key="test-key", elevenlabs_api_key="test-key", max_retries=2)


@pytest.fixture
def no_sleep(monkeypatch):
    """Record waits instead of doing them."""
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    return waits


def claude_reply(answer, stop_reason="end_turn", model="claude-opus-5-5", usage=None):
    text = answer if isinstance(answer, str) else json.dumps(answer)
    return httpx2.Response(
        200,
        headers={"request-id": "req_test"},
        json={
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": [{"type": "text", "text": text}] if text else [],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": usage or {"input_tokens": 1000, "output_tokens": 500},
        },
    )


def error_reply(status, headers=None):
    body = {"type": "error", "error": {"type": "api_error", "message": "nope"}}
    return httpx2.Response(status, headers=headers, json=body)


class FakeClaude:
    """The real Claude class and SDK, wired to a scripted server."""

    def __init__(self, settings, replies):
        self.requests = []
        self.replies = list(replies)
        self.costs = CostTracker()

        def handle(request):
            self.requests.append(json.loads(request.content))
            reply = self.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply if isinstance(reply, httpx2.Response) else claude_reply(reply)

        http = httpx2.Client(transport=httpx2.MockTransport(handle))
        self.claude = Claude(settings, self.costs, http_client=http)


@pytest.fixture
def fake_claude(settings):
    return lambda *replies: FakeClaude(settings, replies)


@pytest.fixture
def outline_json():
    return {
        "title": "Why the Sea Rises and Falls",
        "max_reading_grade": 8,
        "sections": [
            {"heading": f"Part {n}", "objective_ids": [f"O{n}"], "key_points": ["a point"]}
            for n in (1, 2, 3)
        ],
    }


@pytest.fixture
def lesson_json():
    bodies = [
        "A **tide** is the slow rise and fall of the sea. Most coasts see two high tides a day.",
        "The Moon pulls on the sea. The water bulges on the side that faces the Moon.",
        "A tide table lists times and heights. Find the day. Then read the time of high tide.",
    ]
    return {
        "title": "Why the Sea Rises and Falls",
        "sections": [
            {"heading": f"Part {n}", "objective_ids": [f"O{n}"], "body_markdown": body}
            for n, body in enumerate(bodies, 1)
        ],
        "audio_summary": "The sea rises and falls each day. The Moon pulls the water.",
        "mcqs": [
            {
                "question": f"Question {n}?",
                "options": ["Red", "Green", "Blue", "Gold"],
                "correct_index": n % 4,
                "rationale": f"Reason {n}.",
                "objective_id": f"O{n % 3 + 1}",
            }
            for n in range(5)
        ],
        "practice_task": {
            "title": "Plan a beach trip",
            "instructions": "Use a tide table to pick a safe time.",
            "success_criteria": ["You name a time", "You give a reason"],
        },
    }


@pytest.fixture
def review_json():
    def build(verdict="pass", covered=(True, True, True), reading_ok=True, fixes=()):
        return {
            "objective_checks": [
                {"objective_id": f"O{n}", "covered": ok, "evidence": f"Part {n}"}
                for n, ok in enumerate(covered, 1)
            ],
            "reading_level_ok": reading_ok,
            "verdict": verdict,
            "fixes": list(fixes),
        }

    return build


@pytest.fixture
def module(brief, outline_json, lesson_json, review_json):
    from learnforge.export import build_module
    from learnforge.models import Lesson, Outline, Review
    from learnforge.pipeline import Draft, decide

    record = decide(Review(**review_json()), 1, 5.0, 8)
    draft = Draft(Outline(**outline_json), Lesson(**lesson_json), [record])
    return build_module(brief, draft, "claude-opus-5-5")
