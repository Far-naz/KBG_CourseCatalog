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
python -m graph.build_graph
python -m graph.query "inferential statistics"
python -m graph.query "time series" --track applied --dept ECON
python -m graph.query "regression" --evidence     # show the sentences behind each link
python -m graph.query "regression" --direct       # skip indirect uses
python -m graph.query --course KAN-CEADO1004U
python -m graph.query --list
```

## Outputs (in `data/processed/`)
- `graph.json`: node-link JSON (networkx; for the web page later)
- `graph.graphml`: open in Gephi, yEd or Cytoscape
- `concept_matches.csv`: one row per match with the evidence sentence, for checking

## Known limits
- Matching is by phrase, so a concept described in other words is missed. The
  CSV shows what was found; add aliases to `concepts.yaml` when something is missing.
- TEACHES vs APPLIES is decided by the first verb of an objective, which is a heuristic.
- Course order ("1st semester", "Electives", …) is read from the course code.
