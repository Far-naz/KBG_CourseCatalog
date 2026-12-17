# KBG_CourseCatalog: course catalogue + StudyBuddy

A study assistant for Copenhagen Business School students, built on a knowledge graph
of the CBS course catalogue.

- **The catalogue** (`scraper/`, `graph/`, `app/`) shows where a concept you learn, for
  example *inferential statistics*, is taught, applied and expected later: which courses,
  in which semester, on which track.
- **StudyBuddy** (`studybuddy/`, `app.py`) is a personal tutor (Claude) that learns *how*
  each student learns (formats, pace, time of day) and tracks what they know.

Together they let a student:

1. **See and search their study road map**: every course of their programme by semester,
   with how ready they are for it and how much of it they already master.
2. **Find the concepts where they need help**, ranked by how weak they are and how much of
   their programme depends on them, with the reasons spelled out.
3. **Get a personal plan to improve**: in the formats that work for them (podcast-style
   episodes, diagrams, reading, writing, practice), with the foundations to fix first, the
   courses and literature that teach the concept, and when and how long to study.
4. **Have unknown behaviour found out** through conversation with the buddy and short tests:
   a concept diagnostic, format experiments and a morning/evening (chronotype) check.

```
  CBS course catalogue ──► knowledge graph ──────────────┐
  (scraper/)               courses ─TEACHES/APPLIES/      │  catalog.py: every CBS course
                           REQUIRES─► concepts            │  becomes a study pack whose
                           concept ─BUILDS_ON─► concept   │  topics are shared concepts
                                                          ▼
  Student ──► profile ──► learner model ◄── signals ◄── study buddy (Claude)
              questionnaire  formats, pace,   questions,    explains in your formats,
              + chronotype   time of day      feedback,     quizzes you, records results
              + track                         check answers        │
                                  │                                ▼
                                  └────────► concept mastery (per student)
                                                   │
                         roadmap.py: road map · weak concepts · improvement plans · diagnostics
```

## Quick start

```bash
pip install -r requirements.txt
python -m graph.build_graph          # (re)builds the graph and data/processed/catalog.json
streamlit run app.py                 # StudyBuddy web app
```

The welcome screen offers **Log in as Maja**: a fictional example student near the end of
the 1st semester with a realistic study history. See [`docs/demo.md`](docs/demo.md) for a
5-minute walkthrough and how to put the demo online. New students sign up with programme,
start term and track, and get that semester's courses automatically.

After logging in: **🏠 Home** (this semester, where you need help, what your behaviour shows) →
**🙋 Know yourself** (questionnaire, track, chronotype check) →
**🧠 My study skill** (the student's own SKILL.md, see below) →
**🗺️ My road map** (search, programme board, where you need help) → **📋 Course plan** →
**💬 Study buddy** (needs Claude credentials: `ant auth login` or `ANTHROPIC_API_KEY`).

### Each student's study skill (SKILL.md)

StudyBuddy keeps one file per student that says how to teach them, in the Agent Skills
format: language, tone and how answers should look (length, maths, examples, extras such as
podcast episodes or a check question at the end), formats ranked by what they said and what
their behaviour shows, pace, best time of day, concentration span, the questions they ask,
their courses, weak concepts and reviews due, the buddy's notes, and **"My own rules"**
written by the student. The buddy reads it at the start of every session and updates it
when the student says how they want answers ("shorter please", "explain in Danish").
The student owns it: edit it in the app, download it as a zip for Claude.ai (Settings →
Capabilities → Skills), or install it for Claude Code with
`python -m studybuddy skill <you> --install`. Code: `studybuddy/skillfile.py`.
Pick any CBS course in the sidebar, for example *KAN-CEADO1004U · Econometrics*.

Inside Claude Code, open this folder and type `/study` (see `studybuddy/README.md`).
Terminal:

```bash
python -m studybuddy demo           # (re)create the example student
python -m studybuddy onboard
python -m studybuddy search "hypothesis testing"
python -m studybuddy roadmap <you> applied
python -m studybuddy weak <you>
python -m studybuddy improve <you> "time series"
python -m studybuddy skill <you>     # your SKILL.md (add --install for Claude Code)
python -m studybuddy chat <you> KAN-CEAPO1004U
```

The course board `app/index.html` still opens on its own in a browser, with no
student data.

## How StudyBuddy uses the catalogue

| Piece | File | What it does |
|---|---|---|
| Course packs from the catalogue | `studybuddy/catalog.py` | Every CBS course is a study pack: its topics are the concepts it expects you to know, teaches and applies, stored as `concepts.<id>`. `concepts` is the whole library (prerequisites = BUILDS_ON). Hand-written packs in `courses/` join in with `concepts: [...]` on a topic. |
| Concept mastery | `studybuddy/mastery.py` | Bayesian Knowledge Tracing per topic. Because CBS course topics are shared concepts, proving hypothesis testing once counts in every course that uses it; tagged hand-written topics count too (`concept_state`). |
| Road map and weak concepts | `studybuddy/roadmap.py` | `roadmap`: courses of the student's track by semester, with readiness and progress. `weak_spots`: score = (1 − mastery) × importance × (1 + 0.3 × times stuck); proven gaps come before untested concepts. `improvement_plan`: format-specific steps, foundations first, where it is taught, literature, best time and session length. `diagnostic` and `format_experiment`: small tests. |
| Learning behaviour | `studybuddy/profile.py`, `signals.py` | Questionnaire (formats, pace, concentration span, foundations), track and an optional chronotype check are the starting guess; every question, rating and check answer updates the learner model. Accuracy by time of day overrides the chronotype check once there is enough data. |
| The buddy | `studybuddy/buddy.py`, `mcp_server.py` | Claude with tools: plan, topic, record check, learning signals, memory, plus `search_catalog`, `get_roadmap`, `find_weak_concepts`, `how_to_improve`, `get_diagnostic`, `suggest_format_experiment`, `save_chronotype`. Writes podcast-style episodes for listening learners. |

On *learning styles*: StudyBuddy treats formats as preferences and measures what actually
works for each student; it always uses well-supported techniques (retrieval practice,
spacing, worked examples). See `studybuddy/README.md`.

Student data (profile, progress, activity log, chats) is kept as readable files in
`data/students/<student>/` on the student's machine and is not committed.

# The course catalogue knowledge graph

The goal is to help students see where a concept they learn, for example
*inferential statistics*, is used later: which courses teach it, which courses
build on it, and in which programmes.

## How it works
1. **Scrape** course pages from the CBS course catalogue (`scraper/`).
2. **Parse** them into structured records (`data/processed/`).
3. **Extract concepts** from learning objectives and course content, and merge synonyms (`graph/`).
4. **Build the knowledge graph**: courses, concepts, programmes and literature, joined by
   TEACHES, USES, PREREQUISITE, PART_OF and ASSIGNS relationships (see `docs/schema.md`).
5. **Search and explore** the graph in a web page (`app/`).

A later phase can add graph RAG: a question box where an LLM answers using the
relevant part of the graph.

## Current scope
- **Programme:** MSc in Economics and Finance (`KAN¤MScECFI`), 2026/2027 catalogue, English pages
- **Focus:** Department of Economics (ECON) and econometrics/statistics concepts
- **Data:** `data/processed/courses_KAN_MScECFI.json`: the programme's 31 courses plus 4
  prerequisite courses named in their descriptions

## Running the scraper
```bash
pip install -r requirements.txt
python -m scraper.cbs_catalog --programme "KAN¤MScECFI" --follow-prereqs
```
Pages are cached in `data/raw/` (not committed); add `--offline` to re-parse without
downloading, or `--refresh` to download again. Other programme codes are the values of
the programme drop-down on the catalogue's search page.

Each course record holds: code, title, ECTS, type, level, semester, study board,
programmes, coordinators and their departments, academic disciplines, learning
objectives, prerequisites (with any course codes they mention), content, teaching
methods, literature and last-updated date.

## Asking the graph
```bash
python -m graph.build_graph
python -m graph.query "inferential statistics" --dept ECON
```
lists the courses that teach, apply or require the concept, ordered by semester,
then the courses that use it indirectly through methods built on it.

## Web page
Open `app/index.html` in a browser. It shows every course on a board, in columns by
when you take it (prerequisites, core semesters, thesis, electives at any time), and
highlights the courses that teach, apply or require the concept you search, with
filters for track and department. See `app/README.md`.

## Viewing the GraphML file
`data/processed/graph.graphml` holds the whole graph (all node and edge types) for
desktop graph tools:
- **Gephi** (gephi.org): File → Open, choose "Directed" and "Merge" for parallel
  edges; run a ForceAtlas 2 layout; colour nodes by the `kind` attribute and
  filter edges by `type` (e.g. only TEACHES / APPLIES / REQUIRES).
- **Cytoscape Desktop** (cytoscape.org): File → Import → Network from File.
- **yEd** (yworks.com): open the file, then Layout → Hierarchic.

## Roadmap
- [x] Scraper and parser for one programme
- [x] Concept extraction and synonym normalisation (`graph/concepts.yaml`)
- [x] Graph construction and export to JSON/GraphML, with a query tool (see `graph/README.md`)
- [x] Search and visualisation page (`app/index.html`, see `app/README.md`)
- [x] StudyBuddy merged in: personal road map, weak concepts, improvement plans, diagnostics
- [ ] Expand to all programmes and earlier years
- [ ] Show a student's mastery on the static course board (`app/`)
- [ ] Audio for podcast-style episodes (text-to-speech)
- [ ] Optional: graph RAG question answering

## Open decisions
- Whether to use an LLM for concept extraction

## Layout
```
scraper/          download and parse course pages
data/raw/         raw HTML (not committed)
data/processed/   parsed course records, graph, catalog.json (for StudyBuddy)
data/students/    StudyBuddy student data (not committed)
graph/            concept extraction and graph building
app/              static search and visualisation page
docs/schema.md    knowledge graph schema
studybuddy/       StudyBuddy package (learner model, mastery, road map, buddy, MCP server)
courses/          hand-written StudyBuddy course packs
app.py            StudyBuddy web app (Streamlit)
tests/            pytest suite
.claude/, .mcp.json  the /study command for Claude Code
```
