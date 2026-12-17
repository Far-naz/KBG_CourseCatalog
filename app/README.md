# app: "Where is it useful?" course board

A static page for students: search a concept and see which courses teach it,
apply it or expect you to know it, and which use it indirectly through methods
built on it.

## Open it
Open `app/index.html` in a browser (double-click it). No server, internet
connection or library is needed: the data is in `catalogues/`.

To publish it, copy `index.html`, `style.css`, `app.js` and the `catalogues/`
folder to any static host, e.g. a GitHub Pages site.

## What it shows
- **Catalogue menu:** pick which catalogue (study board, programme or
  discipline, and year) to show. It appears when there is more than one.
- **A board of every course**, in columns by when you take it:
  Prerequisites (bachelor or other programme) · core courses by semester ·
  Thesis · Electives (any semester). Only the core courses have a fixed
  semester; electives get their own column.
- **Searching a concept highlights courses** with a solid frame and badges:
  Teaches, Applies, Requires (each a coloured line plus the word), or a dashed
  frame and "Indirect · via …". Courses that do not use the concept stay on
  the board in grey, so every course name is always visible. Highlighted
  courses move to the top of their column, and each column header counts them
  ("3 of 8 use it").
- **"Why?"** on a highlighted card shows the sentences from the course
  description behind the link.
- **Group core courses by track** splits the core columns into one row per
  track (e.g. Advanced and Applied); shown only for catalogues with tracks.
  **Hide unrelated courses** removes the grey cards.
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

The address bar keeps the current view (e.g. `index.html#cat=<id>&concept=time_series&bytrack=1`),
so it can be bookmarked or shared.

## Adding or updating catalogues: the data page
`data.html` fetches catalogues from the CBS course catalogue. A web page cannot
read the CBS site by itself, so it works through the local data app:

```bash
python -m app.server
```

which opens http://localhost:8000/data.html. Choose a year (2010/2011 onwards)
and a study board, click **Fetch courses**, tick the programmes or disciplines to
keep (none ticked = all), name the catalogue and **Save**. Saving with an
existing name, or **Refresh** in the list, updates a catalogue. The app listens
on this computer only (127.0.0.1) and does one download at a time.

After editing `graph/concepts.yaml`, rebuild every catalogue with
`python -m graph.build_graph`.

## Files
- `index.html`, `style.css`, `app.js`: the course board (no build step, no libraries)
- `catalogues/index.js`, `catalogues/<id>.js`: generated catalogue data
- `data.html`, `data.css`, `data.js`: the data page
- `server.py`: the local data app (`python -m app.server`, Python standard library only)
