"""Build the one-page HTML preview: a single file with no outside links or libraries."""

from html import escape

from markdown_it import MarkdownIt

from .models import MCQ, Module

# html=False shows any raw HTML as text, so generated content cannot run scripts.
# Images are off because the page should not load anything from the internet.
_markdown = MarkdownIt("commonmark", {"html": False}).enable("table").disable("image")

_STYLE = """
:root { color-scheme:light dark; --ink:#1d2430; --soft:#5b6575; --line:#d9dee6; --page:#f6f7f9; --card:#fff;
  --accent:#1f5fbf; --good:#17693a; --bad:#a92a2a; --warn:#fff3d6; }
@media (prefers-color-scheme: dark) { :root { --ink:#e8ebf0; --soft:#a5afbe; --line:#39414e;
  --page:#14181f; --card:#1d232c; --accent:#8ab6ff; --good:#7bd6a0; --bad:#ff9c9c; --warn:#4a3b12; } }
* { box-sizing:border-box; }
body { margin:0; background:var(--page); color:var(--ink);
  font:17px/1.65 system-ui,-apple-system,"Segoe UI",sans-serif; }
main { max-width:44rem; margin:0 auto; padding:2.5rem 1.25rem 4rem; }
h1 { font-size:2rem; line-height:1.2; margin:0 0 .5rem; }
h2 { font-size:1.35rem; line-height:1.3; margin:2.5rem 0 .5rem; }
.soft { color:var(--soft); margin:0; }
.notice { background:var(--warn); padding:.75rem 1rem; border-radius:8px; }
audio { width:100%; margin-top:.5rem; }
table { border-collapse:collapse; display:block; overflow-x:auto; }
th,td { border:1px solid var(--line); padding:.4rem .7rem; text-align:left; }
pre { overflow-x:auto; background:var(--card); border:1px solid var(--line); padding:1rem; }
a { color:var(--accent); }
fieldset { background:var(--card); border:1px solid var(--line); border-radius:10px;
  margin:1rem 0; padding:1rem 1.25rem; min-width:0; }
legend { font-weight:600; padding:0; float:left; width:100%; margin-bottom:.5rem; }
label { display:flex; gap:.65rem; clear:both; padding:.4rem 0; cursor:pointer; }
input { accent-color:var(--accent); flex:none; margin-top:.45rem; }
.answer { margin:.5rem 0 0; }
.right b { color:var(--good); } .wrong b { color:var(--bad); }
"""

_SCRIPT = """
document.querySelectorAll('fieldset').forEach(function (box) {
  box.addEventListener('change', function (event) {
    var right = event.target.value === box.dataset.correct;
    var answer = box.querySelector('.answer');
    answer.className = 'answer ' + (right ? 'right' : 'wrong');
    answer.querySelector('b').textContent = right ? 'Correct.' : 'Not quite. Try again.';
    answer.querySelector('span').hidden = !right;
    answer.hidden = false;
  });
});
"""


def _question(number: int, mcq: MCQ) -> str:
    options = "".join(
        f'<label><input type="radio" name="q{number}" value="{i}"><span>{escape(option)}</span></label>'
        for i, option in enumerate(mcq.options)
    )
    return (
        f'<fieldset data-correct="{mcq.correct_index}">'
        f"<legend>{number}. {escape(mcq.question)}</legend>{options}"
        f'<p class="answer" role="status" hidden><b></b> <span>{escape(mcq.rationale)}</span></p>'
        "</fieldset>"
    )


def _list(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{escape(item)}</li>" for item in items) + "</ul>"


def render_preview(module: Module, audio_file: str | None) -> str:
    lesson = module.lesson
    notice = (
        '<p class="notice"><strong>Needs human review.</strong> '
        "This lesson did not pass the automatic review.</p>"
        if module.status == "needs_human_review"
        else ""
    )
    audio = (
        f'<h2>Listen to the summary</h2><audio controls preload="metadata" src="{escape(audio_file)}">'
        "</audio>"
        if audio_file
        else ""
    )
    sections = "".join(
        f"<section><h2>{escape(s.heading)}</h2>{_markdown.render(s.body_markdown)}</section>"
        for s in lesson.sections
    )
    questions = "".join(_question(n, mcq) for n, mcq in enumerate(lesson.mcqs, 1))
    task = lesson.practice_task
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(lesson.title)}</title>
<style>{_STYLE}</style>
</head>
<body>
<main>
<h1>{escape(lesson.title)}</h1>
<p class="soft">For {escape(module.brief.audience)}</p>
{notice}
<h2>What you will learn</h2>
{_list(module.brief.objectives)}
{audio}
{sections}
<h2>Practice: {escape(task.title)}</h2>
{_markdown.render(task.instructions)}
<p>You are done when:</p>
{_list(task.success_criteria)}
<h2>Check yourself</h2>
{questions}
</main>
<script>{_SCRIPT}</script>
</body>
</html>
"""
