import json

import httpx2
import pytest

from learnforge.config import Settings
from learnforge.costs import CostTracker
from learnforge.errors import ConfigError, SpeechError
from learnforge.speech import make_mp3

AUDIO = httpx2.Response(200, headers={"content-type": "audio/mpeg"}, content=b"ID3fake")


@pytest.fixture
def speak(tmp_path, settings):
    def run(*replies):
        requests, queue = [], list(replies)

        def handle(request):
            requests.append(request)
            reply = queue.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply

        costs = CostTracker()
        client = httpx2.Client(transport=httpx2.MockTransport(handle))
        run.requests, run.costs, run.path = requests, costs, tmp_path / "summary.mp3"
        return make_mp3("a" * 1000, run.path, settings, costs, client)

    return run


def test_writes_mp3_and_records_cost(speak):
    assert speak(AUDIO).read_bytes() == b"ID3fake"
    request = speak.requests[0]
    assert request.headers["xi-api-key"] == "test-key"
    assert json.loads(request.content)["model_id"] == "eleven_multilingual_v2"
    assert speak.costs.total_usd == pytest.approx(0.08)
    assert [p.name for p in speak.path.parent.iterdir()] == ["summary.mp3"]


def test_rate_limit_respects_retry_after(speak, no_sleep):
    speak(httpx2.Response(429, headers={"retry-after": "3"}), AUDIO)
    assert no_sleep == [3.0]


def test_server_and_network_errors_back_off(speak, no_sleep):
    speak(httpx2.Response(503), httpx2.ConnectError("down"), AUDIO)
    assert 1 <= no_sleep[0] <= 1.5 and 2 <= no_sleep[1] <= 2.5


def test_gives_up_after_max_retries(speak, no_sleep):
    with pytest.raises(SpeechError, match="after 2 retries"):
        speak(*[httpx2.Response(500)] * 3)
    assert len(speak.requests) == 3
    assert not speak.path.exists()


def test_bad_key_is_not_retried(speak, no_sleep):
    reply = httpx2.Response(401, json={"detail": {"status": "invalid", "message": "Invalid key"}})
    with pytest.raises(SpeechError, match="Invalid key.*ELEVENLABS_API_KEY"):
        speak(reply)
    assert no_sleep == [] and len(speak.requests) == 1


def test_non_audio_reply_is_rejected(speak):
    with pytest.raises(SpeechError, match="not with audio"):
        speak(httpx2.Response(200, json={"ok": True}))
    assert not speak.path.exists()


def test_missing_key(tmp_path):
    with pytest.raises(ConfigError, match="ELEVENLABS_API_KEY"):
        make_mp3("hi", tmp_path / "x.mp3", Settings(), CostTracker())
