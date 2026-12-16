# scraper

Downloads CBS course catalogue pages and parses them into structured records
(title, ECTS, level, programme, semester, learning objectives, prerequisites,
content, literature). Raw HTML goes to `data/raw/`, parsed records to
`data/processed/`.

Check the catalogue's terms of use before scraping, and rate-limit requests.
