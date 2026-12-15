import pytest

from learnforge.errors import ModuleError
from learnforge.export import (
    choose_folder, load_module, render_markdown, slugify, write_module, write_preview,
)
from learnforge.preview import render_preview


def test_module_survives_a_round_trip(tmp_path, module):
    write_module(tmp_path, module)
    assert load_module(tmp_path) == module
    assert {p.name for p in tmp_path.iterdir()} == {"module.json", "lesson.md", "preview.html"}


def test_markdown_has_every_part(module):
    text = render_markdown(module)
    assert text.startswith("# Why the Sea Rises and Falls")
    for part in ("What you will learn", "Practice: Plan a beach trip", "Quiz answers", "Reason 4."):
        assert part in text
    assert "1. **A.** Reason 0." in text


def test_failed_review_is_flagged_everywhere(module):
    flagged = module.model_copy(update={"status": "needs_human_review"})
    for render in (render_markdown, lambda m: render_preview(m, None)):
        assert "Needs human review" in render(flagged)
        assert "Needs human review" not in render(module)


def test_preview_escapes_generated_content(module):
    evil = "<script>alert(1)</script>"
    module.lesson.title = evil
    module.lesson.sections[0].body_markdown = f"{evil}\n\n[x](javascript:alert(1)) ![p](http://a.b/c.png)"
    module.lesson.mcqs[0].options[0] = '"><img src=x onerror=alert(1)>'
    page = render_preview(module, None)
    assert page.count("<script>") == 1  # only our own
    assert "<img" not in page and 'href="javascript' not in page


def test_player_appears_only_when_audio_exists(tmp_path, module):
    write_module(tmp_path, module)
    assert "<audio" not in (tmp_path / "preview.html").read_text(encoding="utf-8")
    (tmp_path / "summary.mp3").write_bytes(b"ID3")
    write_preview(tmp_path, module)
    assert 'src="summary.mp3"' in (tmp_path / "preview.html").read_text(encoding="utf-8")


def test_new_lesson_removes_old_audio(tmp_path, module):
    (tmp_path / "summary.mp3").write_bytes(b"old")
    write_module(tmp_path, module)
    assert not (tmp_path / "summary.mp3").exists()


def test_finished_module_is_not_overwritten_by_accident(tmp_path, brief, module):
    folder = choose_folder(tmp_path, brief, overwrite=False)
    write_module(folder, module)
    with pytest.raises(ModuleError, match="--force"):
        choose_folder(tmp_path, brief, overwrite=False)
    assert choose_folder(tmp_path, brief, overwrite=True) == folder


@pytest.mark.parametrize(
    "text, slug", [("How Tides Work!", "how-tides-work"), ("Café ../../etc", "cafe-etc"), ("潮汐", "lesson")]
)
def test_slugs_are_safe_folder_names(text, slug):
    assert slugify(text) == slug


def test_loading_problems_are_explained(tmp_path):
    with pytest.raises(ModuleError, match="No module found"):
        load_module(tmp_path)
    (tmp_path / "module.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ModuleError, match="damaged"):
        load_module(tmp_path)
