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

## Roadmap
- [ ] Scraper and parser for one programme
- [ ] Concept extraction and synonym normalisation
- [ ] Graph construction and export to JSON
- [ ] Search and visualisation page
- [ ] Expand to all programmes and earlier years
- [ ] Optional: graph RAG question answering

## Open decisions
- Which programme(s) to start with
- English only, or Danish objectives too
- Where the scraper runs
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
