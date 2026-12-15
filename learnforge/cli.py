"""The `learnforge` command: brief, create, audio and tutor."""

import argparse
import logging
import sys
from pathlib import Path

from . import agents, export
from .brief import check_is_new, load_brief, save_new_brief
from .claude_code import ClaudeCode
from .config import Settings, load_settings
from .costs import CostTracker
from .errors import BriefError, LearnForgeError, SpeechError
from .llm import CheckedClaude, Claude
from .log import setup_logging
from .pipeline import create_lesson
from .speech import make_mp3
from .tutor import chat

log = logging.getLogger(__name__)

OK, FAILED, NEEDS_REVIEW = 0, 1, 3


def connect(settings: Settings, costs: CostTracker) -> CheckedClaude:
    backend = ClaudeCode if settings.claude_backend == "claude-code" else Claude
    return backend(settings, costs)


def brief(args, settings: Settings, costs: CostTracker) -> int:
    request = args.request.strip()
    if not request:
        raise BriefError("Say what the lesson is about, for example: learnforge brief \"Excel basics\"")
    path = Path(args.out) if args.out else Path("briefs") / f"{export.slugify(request)}.yaml"
    check_is_new(path)

    text = save_new_brief(path, agents.draft_brief(connect(settings, costs), request))
    print(
        f"\nDraft saved in {path}\n\n{text}\n"
        "Nothing has been built yet. Open the file and check the audience and the three\n"
        f'objectives. When you are happy with it, run:\n  learnforge create "{path}"'
    )
    return OK


def create(args, settings: Settings, costs: CostTracker) -> int:
    # Check everything that can be checked for free before spending anything.
    brief = load_brief(args.brief)
    if not args.no_audio:
        settings.require("elevenlabs_api_key")
    claude = connect(settings, costs)
    folder = export.choose_folder(args.out, brief, args.force)

    draft = create_lesson(claude, brief)
    module = export.build_module(brief, draft, settings.anthropic_model)
    # Saved before the audio step, so an ElevenLabs problem cannot lose the lesson.
    export.write_module(folder, module)
    try:
        if not args.no_audio:
            make_mp3(module.lesson.audio_summary, folder / export.AUDIO_FILE, settings, costs)
            export.write_preview(folder, module)
    except SpeechError as err:
        raise SpeechError(
            f"{err}\nThe lesson itself is saved. To add the audio later, run:\n"
            f'  learnforge audio "{folder}"'
        ) from err
    finally:
        export.write_run_report(folder, costs)

    print(f"\nModule saved in {folder}\nOpen {folder / 'preview.html'} to see it.")
    if not draft.approved:
        print("\nNEEDS HUMAN REVIEW. The reviewer still wanted these fixes:")
        for fix in draft.reviews[-1].fixes:
            print(f"  - {fix}")
        return NEEDS_REVIEW
    return OK


def audio(args, settings: Settings, costs: CostTracker) -> int:
    folder = Path(args.module)
    module = export.load_module(folder)
    make_mp3(module.lesson.audio_summary, folder / export.AUDIO_FILE, settings, costs)
    export.write_preview(folder, module)
    print(f"\nAudio saved in {folder / export.AUDIO_FILE}")
    return OK


def tutor(args, settings: Settings, costs: CostTracker) -> int:
    module = export.load_module(args.module)
    chat(connect(settings, costs), module, input, print)
    return OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="learnforge", description=__doc__)
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    cmd = commands.add_parser("brief", help="draft a YAML brief for you to check and edit")
    cmd.add_argument("request", help='what the lesson is about and who it is for, in "quotes"')
    cmd.add_argument("--out", help="file to save (default: briefs/<your words>.yaml)")
    cmd.set_defaults(run=brief, screen_level=logging.INFO)

    cmd = commands.add_parser("create", help="turn a YAML brief into a lesson module")
    cmd.add_argument("brief", help="path to the YAML brief")
    cmd.add_argument("--out", default="output", help="where module folders go (default: output)")
    cmd.add_argument("--force", action="store_true", help="replace an existing module")
    cmd.add_argument("--no-audio", action="store_true", help="skip the MP3")
    cmd.set_defaults(run=create, screen_level=logging.INFO)

    cmd = commands.add_parser("audio", help="make or remake the MP3 for a saved module")
    cmd.add_argument("module", help="path to the module folder")
    cmd.set_defaults(run=audio, screen_level=logging.INFO)

    cmd = commands.add_parser("tutor", help="chat about a saved module and take its quiz")
    cmd.add_argument("module", help="path to the module folder")
    cmd.set_defaults(run=tutor, screen_level=logging.ERROR)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # older Windows consoles lack some characters

    args = build_parser().parse_args(argv)
    setup_logging(screen_level=args.screen_level)
    costs = CostTracker()
    try:
        return args.run(args, load_settings(), costs)
    except LearnForgeError as err:
        log.debug("Stopped", exc_info=True)
        print(f"\nError: {err}", file=sys.stderr)
        return FAILED
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return FAILED
    finally:
        if costs.steps:
            print(f"\n{costs.table()}")


if __name__ == "__main__":
    sys.exit(main())
