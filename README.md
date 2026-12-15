# LearnForge

Give LearnForge a short learning brief. It gives you back a checked lesson with a quiz, a practice
task, an audio summary, a web preview and a chat tutor.

```
brief.yaml → Planner → Writer → Reviewer → module folder → MP3 → HTML preview
                          ↑        │
                          └─ fixes ┘  (at most 2 revisions)
```

## Set up

You need Python 3.10 or newer, an [ElevenLabs API key](https://elevenlabs.io/app/settings/api-keys)
and one way to reach Claude (see below). In PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
```

On macOS or Linux, activate with `source .venv/bin/activate` and copy with `cp`.

Open `.env` and paste in your keys. LearnForge reads keys from this file only, and git ignores it.

### Two ways to reach Claude

| `CLAUDE_BACKEND` | Uses | Needs |
|---|---|---|
| `api` (default) | Paid API credit, separate from any Claude plan | [`ANTHROPIC_API_KEY`](https://platform.claude.com/) with credit |
| `claude-code` | Your own Claude Pro or Max plan's usage limits | [Claude Code](https://code.claude.com/docs) installed and signed in with that plan. Run `claude` once to sign in |

`claude-code` is for personal use on your own computer. Anthropic does not allow a product to run other
people's requests through a plan login, so use `api` for anything you share or host. LearnForge checks
that Claude Code is signed in with a plan and never passes it an API key. If you have turned on paid
extra usage in your Claude account, going over your plan's limits can still cost money.

## Use

```powershell
learnforge create briefs/example.yaml
learnforge tutor output/how-photosynthesis-works
```

| Command | What it does |
|---|---|
| `learnforge brief "REQUEST"` | AI drafts a YAML brief, saves it and stops, so you can check it. Never replaces an existing file. Add `--out FILE` to choose the name |
| `learnforge create BRIEF` | Builds a module. Add `--no-audio` to skip the MP3, `--force` to replace an existing module, `--out FOLDER` to save elsewhere |
| `learnforge audio MODULE` | Makes or remakes the MP3 for a saved module |
| `learnforge tutor MODULE` | Opens the chat tutor. Type `/quiz` to be tested, `/quit` to leave |

Run commands from the project folder, where `.env` is.

### The brief

Write it yourself, or let AI draft it and then edit it:

```powershell
learnforge brief "Excel for adults new to office work"
```

Always check the draft. The reviewer judges a lesson against its brief, so it cannot tell you that the
brief itself has the wrong audience or goals.

```yaml
topic: How photosynthesis works
audience: 12-year-old students with no chemistry background
objectives:            # exactly three
  - Name the three things a plant needs for photosynthesis
  - Explain in simple words how a plant turns light into food
  - Describe why photosynthesis matters to animals and people
max_reading_grade: 7   # optional US school grade; the planner picks one if you leave it out
min_reading_grade: 4   # optional; stops lessons for adults from reading too simply
```

### What you get

| File | Use |
|---|---|
| `module.json` | Everything, in one structured file. Load this from other tools |
| `lesson.md` | Lesson, practice task, quiz and answers as readable text |
| `summary.mp3` | Spoken summary, about a minute long |
| `preview.html` | One page with the lesson, audio player and clickable quiz. Keep it beside the MP3 |
| `run_report.json` | Time, tokens and cost of each step in that `create` run |

## Run time and cost

**These are estimates, not measurements.** They assume Claude Opus 5.5 at $4 per million input
tokens and $20 per million output tokens, about 50 to 80 output tokens a second, and ElevenLabs
Multilingual v2 at $0.08 per 1,000 characters (prices checked December 2026). Every run prints its
real figures and saves them in `run_report.json`.

| Step | Assumed size | Time | Cost |
|---|---|---|---|
| Planner | 1,000 tokens in, 1,500 out | 20–30 s | $0.03 |
| Writer | 2,500 in, 5,000 out | 60–100 s | $0.11 |
| Reviewer | 4,000 in, 3,000 out | 40–60 s | $0.08 |
| Audio summary | 1,000 characters | 5–20 s | $0.08 |
| **Passes first time** | | **about 2–4 min** | **about $0.30** |
| Each revision (writer + reviewer) | 8,500 in, 8,000 out | 2–3 min | $0.19 |
| **Worst normal case (2 revisions)** | | **about 6–9 min** | **about $0.68** |
| Tutor, per message | 2,500 in (mostly cached), 300 out | 4–6 s | $0.01–0.02 |

With `CLAUDE_BACKEND=claude-code` the Claude steps show as $0 because they use your plan.

**Measured once** (15 December 2026, `claude-code`, Opus 5.5, the example brief, one revision): 123
seconds in total. Planner 10 s, writer 51 s, review 20 s, revision 25 s, second review 12 s, audio 5 s.
The 892-character summary costs $0.07 at list price. Tutor replies took 4 to 5 seconds.

Rate-limit waits add time. An answer that breaks the data rules is asked for again, which adds one
more call. ElevenLabs plans with included credits may cost less. To spend less on Claude, set
`ANTHROPIC_MODEL=claude-sonnet-5-5` in `.env`; it costs half as much per token.

## How it stays reliable

- **Retries:** rate limits, server errors and dropped connections are retried up to 5 times
  (`MAX_RETRIES`), waiting as long as the service asks. Problems that retrying cannot fix, such as a
  wrong key, stop at once with a plain message.
- **Two judges:** Claude reviews the draft, and code checks the measured reading grade and that all
  three objectives are covered. Either can fail a lesson. Grades may miss the target by one.
- **Honest failures:** a lesson that still fails after 2 revisions is saved, but marked "needs human
  review" in every file.
- **Nothing lost:** the lesson is saved before the audio step. If ElevenLabs fails, run
  `learnforge audio` later.
- **Declined requests:** if a safety filter declines a request, Anthropic retries it on another
  Claude model. That step is billed at the other model's price.
- **Logs:** short messages on screen, full detail in `logs/learnforge.log`. Keys are never logged.

Exit codes for scripts: `0` success, `1` error, `2` mistyped command, `3` saved but needs human review.

## Limits to know about

- AI review catches many mistakes, not all. Have someone who knows the topic read a lesson before
  learners rely on it.
- The reviewer can miss numbers that stop matching. One Excel lesson told learners to change a value,
  then quoted the old total. The reviewer passed it, so it was given a step to rework every number in
  order. On that same lesson it still missed the slip, 3 times out of 3. It did catch a similar slip
  while a new version was being written, but one catch does not prove the new step works.
- The tutor must back each answer with a real quote from the lesson, and code checks the quote. That
  blocks off-topic answers. It cannot prove that every word of the explanation follows from the quote.
- The reading grade uses the Flesch-Kincaid formula, which only suits English. It counts sentence and
  word length, so it cannot tell whether the ideas suit the audience.

## Tests

```powershell
pytest
```

The tests use fake servers. They need no keys, no internet and cost nothing.

## The code

| File | Job |
|---|---|
| `cli.py` | The commands you type |
| `pipeline.py` | Runs the agents in order and decides pass or fail |
| `agents.py` | Instructions for the planner, writer and reviewer |
| `llm.py` | Talks to Claude through the API and checks every answer |
| `claude_code.py` | Talks to Claude through Claude Code, using your plan |
| `speech.py` | Talks to ElevenLabs |
| `tutor.py` | Chat tutor and quiz |
| `models.py` | The shape and rules of all data |
| `readability.py` | Measures the reading grade |
| `export.py`, `preview.py` | Write the module folder and the HTML page |
| `brief.py`, `config.py` | Load and save briefs, load `.env` |
| `costs.py`, `log.py`, `errors.py` | Prices and totals, logging, error messages |
