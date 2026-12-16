# app: "Where is it useful?" web page

A static page for students: search a concept and see which courses teach it,
apply it or expect you to know it, ordered from prerequisites to thesis, plus
the courses that use it indirectly through methods built on it.

## Open it
Open `app/index.html` in a browser (double-click it). No server or internet
connection is needed: d3 is in `vendor/` and the data is in `graph-data.js`.

To publish it, any static host works, e.g. GitHub Pages serving the repository;
the page is then at `<site>/app/`.

## What it shows
- **Timeline network:** courses are dots in shaded columns by when you take
  them (bachelor prerequisites, 1st semester, 2nd semester, electives, thesis).
  Concepts are diamonds in the white lanes between the columns, each in the
  lane next to the courses that use it, so reading left to right follows the
  programme. Filled dots are mandatory courses, rings are electives; bigger
  nodes have more links.
- **Quiet until focused:** all links are pale grey. Hover a node to light up its
  links; search a concept or click a node to focus it. Focused links show their
  role by colour and dash: teaches (solid blue), applies (dashed orange),
  requires (dotted green). Courses that use the concept only indirectly get a
  dashed grey ring. Everything else fades out, and the view zooms to fit.
- **List:** below the graph, the same results as cards, with the sentences
  behind every link ("Why this link?").
- **Course view:** what a course expects you to know, what it teaches and
  applies, and the earlier and later courses named in prerequisites.
- **Filters:** track (Advanced / Applied), coordinating department, and
  whether to include indirect uses. Filtered-out courses are greyed out rather
  than removed, so the layout never jumps.

Labels keep the same size at any zoom; the most important ones are placed first
and any label that would overlap another is left out (hover to see it).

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
- `vendor/d3.min.js`: d3 7.9.2, ISC licence (`vendor/d3.LICENSE`)
