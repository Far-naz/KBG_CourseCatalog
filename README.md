# KBG_CourseCatalog

A knowledge graph of Copenhagen Business School courses, built from the course
learning objectives published each year in the CBS course catalogue.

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

## Roadmap
- [x] Scraper and parser for one programme
- [x] Concept extraction and synonym normalisation (`graph/concepts.yaml`)
- [x] Graph construction and export to JSON/GraphML, with a query tool (see `graph/README.md`)
- [ ] Search and visualisation page
- [ ] Expand to all programmes and earlier years
- [ ] Optional: graph RAG question answering

## Open decisions
- Whether to use an LLM for concept extraction

## Layout
```
scraper/          download and parse course pages
data/raw/         raw HTML (not committed)
data/processed/   parsed course records
graph/            concept extraction and graph building
app/              search and visualisation page
docs/schema.md    knowledge graph schema
```
