# StudyBuddy

> Part of the course catalogue repository: see the [main README](../README.md) for how StudyBuddy
> uses the catalogue's knowledge graph (road map, weak concepts, improvement plans). Commands below run
> from the repository root.

A personal, adaptive study companion for new bachelor and master students.
Teaching is the same for every student. StudyBuddy isn't: it learns how *you*
learn, then becomes a buddy that tracks your pace in each course.

## How it works

```
1. Know yourself  ──►  2. Personal plan  ──►  3. Study buddy (Claude)
   questionnaire        mastery per topic       explains in your formats,
   + observed data      prerequisites           quizzes you, records results,
   = "requirements"     pace & reviews          remembers what works for you
                               ▲                         │
                               └──── activity log ◄──────┘
```

| Layer | File | What it does |
|---|---|---|
| Learner profile | `studybuddy/profile.py` | Questionnaire: preferred formats (visual, listening, reading, writing, practice), best study times, pace, concentration span, background. This is only the **starting point**. |
| Learning from behaviour | `studybuddy/signals.py` | Continuously learns how the student learns from (1) every question they type: requested formats, question style (why / how / examples / proofs / exams), pace and confusion cues, time of day; (2) 👍/👎 on buddy replies, credited to the formats each reply used; (3) the buddy's own observations ("the diagram made it click"); (4) right/wrong check answers per format. The questionnaire counts as ~8 pieces of evidence, so behaviour takes over after roughly 10–20 signals. The learned pace also changes how much evidence mastery requires. |
| Course packs | `courses/<id>/course.yaml` | One YAML file per course: topics, prerequisites (also across courses, e.g. `linear_algebra.eigen`), objectives, resources per format. |
| Personal pace | `studybuddy/mastery.py` | Bayesian Knowledge Tracing per topic. A "fast" student needs fewer correct checks to master a topic than a "thorough" one, and each topic can be set to *skim* or *deep*. Mastered topics come back for spaced review (1, 3, 7, 14, 30, 60 days). Missing foundations are flagged, not skipped. |
| The buddy | `studybuddy/buddy.py` | A Claude agent whose system prompt is built from the student's profile, the course map and its own memory file (`notes.md`) about this student. Tools let it read the plan, record quiz answers, change pace, log study time and remember observations. |
| UI | `app.py` (web), `python -m studybuddy` (terminal) | |

Everything about a student is stored as readable files in `data/students/<student>/`:
`profile.json`, `progress.json`, `sessions.jsonl`, `notes.md` and the chats.

### A note on "learning styles"
Research gives little support to the idea that teaching matched to a self-reported
style (visual/auditory/...) improves learning *by itself*. So StudyBuddy treats
formats as **preferences**: they matter for motivation, and the buddy uses them.
It also measures which formats and times actually work for each student, and
it always relies on well-supported techniques: retrieval practice, spacing,
worked examples, interleaving and self-explanation. This also makes the system
a natural research instrument. The activity log is a panel dataset of
learning behaviour.

### What the student sees
The **My plan** tab shows *"what you said vs what your behaviour shows"*: stated and learned
format preferences, the kinds of questions they ask, their actual pace, their most active
times and where they got stuck. Every signal is a readable line in `data/students/<student>/sessions.jsonl`.

## Getting started

```bash
pip install -r requirements.txt
```

```bash
ant auth login   # or: export ANTHROPIC_API_KEY=...
```

```bash
streamlit run app.py
```

Then: **1 · Know yourself** → pick a course → **2 · My plan** → **3 · Study buddy**.

Terminal version:

```bash
python -m studybuddy onboard
```

```bash
python -m studybuddy chat <your_name> econometrics
```

## Using StudyBuddy inside Claude Code

Claude Code itself can be your study buddy. It uses your normal Claude subscription, so no separate API key is needed.

1. Install the requirements (see above) so `python3` can import `anthropic`, `pyyaml` and `mcp`.
2. Open this folder in Claude Code. The first time, approve the **studybuddy** MCP server when asked.
3. Type:

```
/study econometrics
```

New students are onboarded through a short conversation. After that, Claude Code teaches in your style, quizzes you,
and keeps learning how you learn, using the same data as the web app.

What's included:

| File | What it does |
|---|---|
| `.claude/skills/study/SKILL.md` | The `/study [course] [name]` command: the tutoring approach and when to use each tool |
| `.mcp.json` + `studybuddy/mcp_server.py` | The buddy's tools: plan, topics, quiz answers, pace, learning signals, "did that help?" ratings, memory, onboarding, new courses |
| `.claude/settings.json` + `studybuddy/claude_session.py` | A hook that learns from every question you type during a `/study` session (only that session; normal coding chats are ignored). It also pre-approves the studybuddy tools so you aren't asked each time. |

Use the web app (`streamlit run app.py`) to see your progress charts and "what you said vs what your behaviour shows".

If your Python is called `python` rather than `python3` (common on Windows), change `python3` in `.mcp.json` and
`.claude/settings.json`.

## Adding a course (students can do this themselves)

```bash
python -m studybuddy new-course macroeconometrics "Macroeconometrics"
```

Then edit `courses/macroeconometrics/course.yaml`. Only `id` and `title` are
required for each topic. Link to foundations with prerequisites like
`linear_algebra.eigen` or `econometrics.ols`, and StudyBuddy works out what
you're ready for. You can also do this in the **4 · Add a course** tab.

Included courses: `linear_algebra`, `optimization`, `econometrics`.

## Configuration

| Env var | Default | |
|---|---|---|
| `STUDYBUDDY_MODEL` | `claude-opus-5-5` | Claude model used by the buddy |
| `STUDYBUDDY_EFFORT` | `medium` | `low` is cheaper and faster for chat, `high` gives deeper explanations |
| `STUDYBUDDY_HOME` | repo folder | where `data/` and `courses/` live |

Server-side refusal fallback (`fallbacks: "default"`) is on, so a request that
the model declines is retried on a fallback model.

## Tests

```bash
python -m pytest -q
```

The agent loop is tested with a scripted fake client, so no API key is needed.

## Ideas for next steps
- Multi-user deployment (login, a database instead of files) for a whole cohort
- Teacher dashboard: anonymised view of where the cohort struggles
- Import lecture slides or notes per course, so the buddy can cite *your* course material
- Audio output (text-to-speech) for students who prefer listening
- Study-time reminders scheduled at each student's observed best time
