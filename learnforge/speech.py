"""Turn the lesson summary into an MP3 with ElevenLabs."""

import logging
import random
import time
from pathlib import Path

import httpx2

from .config import Settings
from .costs import CostTracker, Step, speech_cost
from .errors import SpeechError

log = logging.getLogger(__name__)

MAX_WAIT_SECONDS = 60.0


def _wait_seconds(attempt: int, response: httpx2.Response | None) -> float:
    """Do what the server asks; otherwise wait 1, 2, 4... seconds plus a little randomness."""
    if response is not None:
        try:
            asked = float(response.headers.get("retry-after", ""))
        except ValueError:
            asked = 0.0
        if 0 < asked <= MAX_WAIT_SECONDS:
            return asked
    return min(2.0**attempt, MAX_WAIT_SECONDS) + random.uniform(0, 0.5)


def _reason(response: httpx2.Response) -> str:
    try:
        detail = response.json().get("detail", "")
    except (ValueError, AttributeError):
        return response.text[:200]
    return str(detail.get("message", detail) if isinstance(detail, dict) else detail)[:300]


def make_mp3(
    text: str,
    destination: str | Path,
    settings: Settings,
    costs: CostTracker,
    http_client: httpx2.Client | None = None,
) -> Path:
    settings.require("elevenlabs_api_key")
    destination = Path(destination)
    client = http_client or httpx2.Client(timeout=120)
    started = time.monotonic()
    try:
        audio = _request_audio(client, text, settings)
    finally:
        if http_client is None:
            client.close()

    # Write to a temporary name first, so a crash never leaves half an MP3 behind.
    partial = destination.with_suffix(".part")
    partial.write_bytes(audio)
    partial.replace(destination)

    seconds = time.monotonic() - started
    costs.add(
        Step(
            name="Audio summary",
            model=settings.elevenlabs_model,
            seconds=seconds,
            cost_usd=speech_cost(settings.elevenlabs_model, len(text)),
            characters=len(text),
        )
    )
    log.info("Audio summary: done in %.1fs (%d characters)", seconds, len(text))
    return destination


def _request_audio(client: httpx2.Client, text: str, settings: Settings) -> bytes:
    url = f"{settings.elevenlabs_base_url}/v1/text-to-speech/{settings.elevenlabs_voice_id}"
    for attempt in range(settings.max_retries + 1):
        response = None
        try:
            response = client.post(
                url,
                params={"output_format": "mp3_44100_128"},
                headers={"xi-api-key": settings.elevenlabs_api_key},
                json={"text": text, "model_id": settings.elevenlabs_model},
            )
        except httpx2.TransportError as err:
            problem = f"connection problem ({type(err).__name__})"
        else:
            if response.is_success:
                if not response.content or "audio" not in response.headers.get("content-type", ""):
                    raise SpeechError("ElevenLabs replied, but not with audio.")
                return response.content
            problem = f"error {response.status_code}: {_reason(response)}"
            if response.status_code != 429 and response.status_code < 500:
                hint = (
                    " Check ELEVENLABS_API_KEY and your remaining credits."
                    if response.status_code in (401, 402, 403)
                    else ""
                )
                raise SpeechError(f"ElevenLabs {problem}.{hint}")

        if attempt < settings.max_retries:
            wait = _wait_seconds(attempt, response)
            log.warning("ElevenLabs %s. Retrying in %.1fs", problem, wait)
            time.sleep(wait)
    raise SpeechError(f"ElevenLabs still failing after {settings.max_retries} retries: {problem}")
