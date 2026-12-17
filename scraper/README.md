# scraper

Downloads CBS course catalogue pages and parses them into structured records
(title, ECTS, level, programme, semester, learning objectives, prerequisites,
content, literature, disciplines, departments). Raw HTML is cached in `data/raw/`.

- `cbs_catalog.py`: the HTTP client (one request every 1.5 seconds), the page
  parser, and listings of years (`list_volumes`), study boards
  (`list_study_boards`) and a study board's courses (`board_courses`) for any
  year since 2010/2011. Its own command line searches the current year by
  programme code.
- `catalogues.py`: saves catalogues (one study board in one year, optionally
  narrowed to programmes or disciplines) in `data/catalogues/<id>/` and builds
  their graphs; used by the data app (`python -m app.server`) and its own
  command line (`python -m scraper.catalogues --help`).

Check the catalogue's terms of use before scraping, and keep the request delay.
