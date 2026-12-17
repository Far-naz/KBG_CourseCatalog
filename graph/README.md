# graph

Builds the knowledge graph from the scraped course records and answers
"where is this concept taught, applied and required?"

## Files
- `concepts.yaml`: the concept vocabulary. Each concept has synonyms (aliases),
  a parent (`broader`) and the concepts it depends on (`builds_on`). Edit this
  file to add concepts or fix matches, then rebuild.
- `build_graph.py`: matches concepts in each course's learning objectives,
  content and prerequisites, and writes the graph.
- `query.py`: command-line search over the graph.

## How a course is linked to a concept
Every sentence of the objectives, content and prerequisites is matched against
the vocabulary. Each match is labelled:

| Edge | Meaning | Where it comes from |
|---|---|---|
| TEACHES | the course covers the concept | objectives and content |
| APPLIES | the course uses it as a tool | objectives starting "Apply", "Use", "Estimate", "Perform"… |
| REQUIRES | the course expects it as prior knowledge | prerequisites, or "builds on…", "students are expected to…" |

Sentences that negate a requirement ("Knowledge of R is not required") or point
to later courses ("…following courses like Derivatives") are skipped, and
programme names are removed before matching. Every edge keeps the sentences it
came from, so each link can be checked.

## Run
```bash
python -m graph.build_graph                        # every catalogue in data/catalogues/
python -m graph.build_graph --catalogue <id>       # one catalogue
python -m graph.query --catalogues                 # list catalogue ids
python -m graph.query "inferential statistics"     # default: MSc in Economics and Finance 2026/2027
python -m graph.query "inferential statistics" --catalogue <id>
python -m graph.query "time series" --track applied --dept ECON
python -m graph.query "regression" --evidence     # show the sentences behind each link
python -m graph.query "regression" --direct       # skip indirect uses
python -m graph.query --course KAN-CEADO1004U
python -m graph.query --list
```

## Outputs (in `data/catalogues/<id>/`, plus `app/catalogues/<id>.js` for the board)
- `graph.json`: node-link JSON (networkx; used by `query.py`)
- `graph.graphml`: open in Gephi, yEd or Cytoscape
- `concept_matches.csv`: one row per match with the evidence sentence, for checking

## Known limits
- Matching is by phrase, so a concept described in other words is missed. The
  CSV shows what was found; add aliases to `concepts.yaml` when something is missing.
- TEACHES vs APPLIES is decided by the first verb of an objective, which is a heuristic.
- Course order is worked out from the course data: courses outside the
  selection are prerequisites; mandatory courses are core courses, with the
  semester taken from the digit after the "O" in codes such as KAN-CEADO2004U
  and a thesis or bachelor project placed last; other courses are electives.
  Older codes (2015/2016, for example) do not follow this numbering, so their
  semesters are approximate.
- Tracks: core courses whose codes fall into two or more groups (e.g.
  KAN-CEAD… and KAN-CEAP…) are split into tracks. Names come from
  `KNOWN_TRACKS` in `build_graph.py` or `"tracks"` in a catalogue's
  `catalogue.json`. Electives have no track: they are open to all.
