# app: "Where is it useful?" course board

A static page for students: search a concept and see which courses teach it,
apply it or expect you to know it, and which use it indirectly through methods
built on it.

## Open it
Open `app/index.html` in a browser (double-click it). No server, internet
connection or library is needed: the data is in `graph-data.js`.

To publish it, any static host works, e.g. GitHub Pages serving the repository;
the page is then at `<site>/app/`.

## What it shows
- **A board of every course**, in columns by when you take it:
  Prerequisites (bachelor or other programme) · 1st semester (core) ·
  2nd semester (core) · Thesis · Electives (any semester). Only the core
  courses have a fixed semester; electives get their own column.
- **Searching a concept highlights courses** with a solid frame and badges:
  Teaches, Applies, Requires (each a coloured line plus the word), or a dashed
  frame and "Indirect · via …". Courses that do not use the concept stay on
  the board in grey, so every course name is always visible. Highlighted
  courses move to the top of their column, and each column header counts them
  ("3 of 8 use it").
- **"Why?"** on a highlighted card shows the sentences from the course
  description behind the link.
- **Group core courses by track** splits the core columns into an Advanced and
  an Applied row. **Hide unrelated courses** removes the grey cards.
- **Course details:** click a course name for what it teaches, applies and
  expects you to know (click any of these to search it), the earlier and later
  courses named in prerequisites, and the learning objectives.
- **CBS catalogue links:** the course code on each card (and "Open in the CBS
  course catalogue" in the details) opens the course's catalogue page in a new tab.
- **Filters:** choosing a track removes the other track's core courses from
  the board. Electives are open to both tracks and stay, as do prerequisite
  courses.
  The department filter greys out courses from other departments, and you can
  include or leave out indirect uses.
- **All concepts** lists every concept with its course count.

The address bar keeps the current view (e.g. `index.html#concept=time_series&bytrack=1`),
so it can be bookmarked or shared.

## Updating the data
`graph-data.js` is generated; after changing the scraped data or
`graph/concepts.yaml`, run:

```bash
python -m graph.build_graph
```

## Files
- `index.html`, `style.css`, `app.js`: the page (no build step, no libraries)
- `graph-data.js`: generated data (courses, concepts, links with evidence)
