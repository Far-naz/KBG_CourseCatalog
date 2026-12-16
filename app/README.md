# app: "Where is it useful?" web page

A static page for students: search a concept and see which courses teach it,
apply it or expect you to know it, ordered from prerequisites to thesis, plus
the courses that use it indirectly through methods built on it.

## Open it
Open `app/index.html` in a browser (double-click it). No server or internet
connection is needed: the graph library is in `vendor/` and the data is in
`graph-data.js`.

To publish it, any static host works, e.g. GitHub Pages serving the repository;
the page is then at `<site>/app/`.

## What it shows
- **Pathway graph:** concepts on the left, then courses in columns by when you
  meet them. Line style and colour show the link: teaches (solid), applies
  (dashed), requires (dotted), indirect (thin grey). Dashed boxes are electives.
  Hover for details, click a course to open it, click a concept to search it.
- **List:** the same results as cards with the sentences behind every link
  ("Why this link?").
- **Course view:** what a course expects you to know, what it teaches and
  applies, and the earlier and later courses named in prerequisites.
- **Filters:** track (Advanced / Applied), coordinating department, and
  whether to include indirect uses.

The address bar keeps the current search (e.g. `index.html#concept=time_series&dept=ECON`),
so a view can be bookmarked or shared.

## Updating the data
`graph-data.js` is generated; after changing the scraped data or
`graph/concepts.yaml`, run:

```bash
python -m graph.build_graph
```

## Files
- `index.html`, `style.css`, `app.js`: the page (no build step)
- `graph-data.js`: generated data (courses, concepts, links with evidence)
- `vendor/cytoscape.min.js`: Cytoscape.js 3.35.1, MIT licence (`vendor/cytoscape.LICENSE`)
