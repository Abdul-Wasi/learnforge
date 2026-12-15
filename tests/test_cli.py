"""Whole-program tests: the real command against a fake server on this machine."""

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from learnforge.brief import load_brief, save_new_brief
from learnforge.cli import FAILED, NEEDS_REVIEW, OK, main
from learnforge.errors import BriefError
from learnforge.models import Brief

from .conftest import claude_reply

BRIEF = """
topic: Tides
audience: Curious 12-year-olds
objectives: [Define a tide, Explain the Moon's pull, Read a tide table]
max_reading_grade: 8
"""


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A folder with .env and brief.yaml, and one server playing both companies."""
    state = {"claude": [], "audio_status": 200, "calls": []}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            state["calls"].append(self.path)
            if "text-to-speech" in self.path:
                status, kind, body = state["audio_status"], "audio/mpeg", b"ID3fake"
            else:
                status, kind = 200, "application/json"
                body = claude_reply(state["claude"].pop(0)).content
            self.send_response(status)
            self.send_header("content-type", kind)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    (tmp_path / ".env").write_text(
        f"ANTHROPIC_API_KEY=secret-a\nELEVENLABS_API_KEY=secret-e\nMAX_RETRIES=0\n"
        f"ANTHROPIC_BASE_URL={url}\nELEVENLABS_BASE_URL={url}\n"
    )
    (tmp_path / "brief.yaml").write_text(BRIEF)
    monkeypatch.chdir(tmp_path)
    state["folder"] = tmp_path / "output" / "tides"
    yield state
    server.shutdown()
    server.server_close()
    logging.basicConfig(force=True)  # release the log file


def test_create_builds_the_whole_module(world, outline_json, lesson_json, review_json, capsys):
    world["claude"] = [outline_json, lesson_json, review_json()]
    assert main(["create", "brief.yaml"]) == OK
    assert {p.name for p in world["folder"].iterdir()} == {
        "module.json", "lesson.md", "summary.mp3", "preview.html", "run_report.json",
    }
    assert json.loads((world["folder"] / "module.json").read_text("utf-8"))["status"] == "approved"
    report = json.loads((world["folder"] / "run_report.json").read_text("utf-8"))
    assert [s["name"] for s in report["steps"]] == ["Planner", "Writer", "Reviewer", "Audio summary"]
    assert "<audio" in (world["folder"] / "preview.html").read_text("utf-8")
    assert "Total" in capsys.readouterr().out
    assert "secret-" not in open("logs/learnforge.log", encoding="utf-8").read()


DRAFT = {
    "topic": "Café maths: giving change",
    "audience": "New café staff",
    "objectives": ["Add up an order", "Work out the change", "Count change back aloud"],
    "max_reading_grade": 8,
}


def test_brief_saves_a_usable_draft_and_stops(world, capsys):
    world["claude"] = [DRAFT]
    assert main(["brief", "giving change"]) == OK
    path = Path("briefs/giving-change.yaml")
    assert load_brief(path).model_dump() == DRAFT
    assert len(world["calls"]) == 1 and not Path("output").exists()
    assert "Nothing has been built yet" in capsys.readouterr().out


def test_brief_never_replaces_a_file(world, capsys):
    before = Path("brief.yaml").read_bytes()
    assert main(["brief", "tides", "--out", "brief.yaml"]) == FAILED
    assert "never replaces" in capsys.readouterr().err
    assert world["calls"] == []  # refused before using Claude
    with pytest.raises(BriefError, match="never replaces"):  # a file that appears during drafting
        save_new_brief(Path("brief.yaml"), Brief(**DRAFT))
    assert Path("brief.yaml").read_bytes() == before


def test_brief_needs_a_request(world):
    assert main(["brief", "  "]) == FAILED
    assert world["calls"] == []


def test_failed_review_still_saves_but_signals(world, outline_json, lesson_json, review_json, capsys):
    fail = review_json("fail", fixes=["Explain spring tides"])
    world["claude"] = [outline_json, lesson_json, fail, lesson_json, fail, lesson_json, fail]
    assert main(["create", "brief.yaml", "--no-audio"]) == NEEDS_REVIEW
    assert "Explain spring tides" in capsys.readouterr().out


def test_audio_failure_keeps_the_lesson_and_can_be_retried(
    world, outline_json, lesson_json, review_json, capsys
):
    world["claude"] = [outline_json, lesson_json, review_json()]
    world["audio_status"] = 500
    assert main(["create", "brief.yaml"]) == FAILED
    assert "learnforge audio" in capsys.readouterr().err
    assert (world["folder"] / "module.json").exists()
    assert (world["folder"] / "run_report.json").exists()

    world["audio_status"] = 200
    assert main(["audio", str(world["folder"])]) == OK
    assert (world["folder"] / "summary.mp3").exists()


def test_free_checks_run_before_any_paid_call(world, capsys):
    world["folder"].mkdir(parents=True)
    (world["folder"] / "module.json").write_text("{}")
    assert main(["create", "brief.yaml"]) == FAILED
    assert main(["create", "missing.yaml"]) == FAILED
    env = open(".env").read().replace("ELEVENLABS_API_KEY=secret-e", "ELEVENLABS_API_KEY=")
    open(".env", "w").write(env)
    assert main(["create", "brief.yaml", "--force"]) == FAILED
    assert world["calls"] == []


def test_tutor_command(world, outline_json, lesson_json, review_json, monkeypatch, capsys):
    answer = {"kind": "answer", "quote": "The Moon pulls on the sea.", "answer": "The Moon tugs it."}
    world["claude"] = [outline_json, lesson_json, review_json(), answer]
    main(["create", "brief.yaml", "--no-audio"])
    lines = iter(["why?", "/quiz", "A", "B", "C", "D", "A", "/quit"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(lines))
    assert main(["tutor", str(world["folder"])]) == OK
    out = capsys.readouterr().out
    assert "The Moon tugs it." in out and "5 out of 5" in out
