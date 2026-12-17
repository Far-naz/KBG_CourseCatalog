# KBG_CourseCatalog

A knowledge graph of Copenhagen Business School courses, built from the course
learning objectives published each year in the CBS course catalogue.

The goal is to help students see where a concept they learn, for example
*inferential statistics*, is used later: which courses teach it, which courses
build on it, and in which programmes.

## How it works
1. **Scrape** course pages from the CBS course catalogue (`scraper/`), for any year since
   2010/2011, as **catalogues**: one study board in one year, optionally narrowed to some
   programmes or academic disciplines.
2. **Parse** them into structured records (`data/catalogues/<id>/courses.json`).
3. **Extract concepts** from learning objectives and course content, and merge synonyms (`graph/`).
4. **Build the knowledge graph**: courses, concepts, programmes and literature, joined by
   TEACHES, USES, PREREQUISITE, PART_OF and ASSIGNS relationships (see `docs/schema.md`).
5. **Search and explore** the graph in a web page (`app/`).

A later phase can add graph RAG: a question box where an LLM answers using the
relevant part of the graph.

## Catalogues
The repository comes with one catalogue: **MSc in Economics and Finance 2026/2027**
(31 courses plus 4 prerequisite courses named in their descriptions). Add more with the
data app or the command line below. The concept vocabulary is written for economics,
finance and statistics, so other subjects get fewer concept links until
`graph/concepts.yaml` is extended.

### Data app (recommended)
```bash
pip install -r requirements.txt
python -m app.server
```
This opens **http://localhost:8000/data.html** (it runs only on your computer; stop it
with Ctrl+C). There you choose a **year** and a **study board**, click **Fetch courses**,
tick the **programmes** or **disciplines** to keep, and **Save catalogue**. Saved
catalogues can be refreshed or deleted there, and appear in the course board's
**Catalogue** menu. Older course pages (2015/2016, for example) do not list programmes; for such
years the whole study board (optionally narrowed by discipline) is used.

### Command line (PowerShell or any shell)
```bash
python -m scraper.catalogues volumes
python -m scraper.catalogues boards --volume 2025/2026
python -m scraper.catalogues summary --volume 2025/2026 --study-board KAN-FOEM
python -m scraper.catalogues add --volume 2025/2026 --study-board KAN-FOEM --programme "MSc in Economics and Finance" --follow-prereqs
python -m scraper.catalogues list
python -m scraper.catalogues refresh <id>
python -m scraper.catalogues remove <id>
```
Pages are downloaded one every 1.5 seconds and cached in `data/raw/` (not committed), so
saving a different selection from the same study board does not download them again.

Each course record holds: code, title, ECTS, type, level, semester, study board,
programmes, coordinators and their departments, academic disciplines, learning
objectives, prerequisites (with any course codes they mention), content, teaching
methods, literature and last-updated date.

## Asking the graph
```bash
python -m graph.build_graph                       # rebuild every catalogue
python -m graph.query "inferential statistics" --dept ECON
python -m graph.query "time series" --catalogue <id>
```
lists the courses that teach, apply or require the concept, ordered by semester,
then the courses that use it indirectly through methods built on it.

## Web page
Open `app/index.html` in a browser (or http://localhost:8000/ while the data app runs).
It shows every course of a catalogue on a board, in columns by when you take it
(prerequisites, core semesters, thesis, electives at any time), and highlights the
courses that teach, apply or require the concept you search, with filters for track and
department. See `app/README.md`.

To publish the board, copy `app/index.html`, `app/style.css`, `app/app.js` and the
`app/catalogues/` folder to your site. The data page (`data.html`) needs the local app,
so it stays in the repository.

## Viewing the GraphML file
`data/catalogues/<id>/graph.graphml` holds a catalogue's whole graph (all node and edge types) for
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
- [x] Any study board, programme or discipline, any year since 2010/2011 (data app)
- [ ] Optional: graph RAG question answering

## Open decisions
- Whether to use an LLM for concept extraction

## Layout
```
scraper/          download and parse course pages
data/raw/         raw HTML (not committed)
data/catalogues/  one folder per catalogue: settings, courses, graph
graph/            concept extraction and graph building
app/              course board (index.html), data page (data.html), local data app (server.py)
app/catalogues/   catalogue data for the board (generated)
docs/schema.md    knowledge graph schema
```
