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
- **Network in three layers**, sharing one left-to-right axis:
  - *Top, core timeline:* the mandatory courses, which have a fixed semester,
    grouped 1st semester → 2nd semester → thesis, one row per track
    (Advanced, Applied).
  - *Middle, concepts* (diamonds), ordered by the core courses they connect to.
  - *Bottom, electives and prerequisite courses:* these have no fixed
    semester, so they are not put on the timeline. Each is ordered by the
    concepts it uses: an elective towards the right builds on what the later
    core courses cover; it does not mean you take it later.
  Filled dots are core courses, rings electives, grey squares prerequisite
  courses (bachelor or other programme); bigger nodes have more links.
- **Quiet until focused:** all links are pale grey. Hover a node to light up its
  links; search a concept or click a node to focus it. Focused links show their
  role by colour and dash: teaches (solid blue), applies (dashed orange),
  requires (dotted green). Courses that use the concept only indirectly get a
  dashed grey ring. Everything else fades out, and the view zooms to fit.
- **List:** below the graph, the same results as cards, with the sentences
  behind every link ("Why this link?").
- **CBS catalogue links:** the course code on each card, and "Open in the CBS
  course catalogue" in the course view, open the course's catalogue page in a
  new tab. In the graph, Ctrl-click (⌘-click on a Mac) or middle-click a course.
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
