"""Scrape and parse the CBS course catalogue (https://kursuskatalog.cbs.dk).

Usage examples (run from the repository root):

    # MSc in Economics and Finance, current volume, English pages
    python -m scraper.cbs_catalog --programme "KAN¤MScECFI"

    # Also fetch courses named in the prerequisites (e.g. bachelor econometrics)
    python -m scraper.cbs_catalog --programme "KAN¤MScECFI" --follow-prereqs

    # Re-parse already downloaded pages without hitting the site
    python -m scraper.cbs_catalog --programme "KAN¤MScECFI" --offline

Raw HTML is cached in data/raw/<volume>/<code>.html; this command writes
parsed records as JSON to data/processed/ (catalogues use data/catalogues/).

The search above only covers the current volume. For any volume, including
archived ones back to 2010/2011, use the study-board listings
(list_volumes, list_study_boards, board_courses, fetch_courses); the
catalogue tool in scraper/catalogues.py and the data app build on them.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup, Tag

BASE_URL = "https://kursuskatalog.cbs.dk"
USER_AGENT = "KBG-CourseCatalog research scraper (python-requests)"
REPO_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = REPO_ROOT / "data" / "raw"
PROCESSED_DIR = REPO_ROOT / "data" / "processed"

# Course codes look like BA-BHAAI1108U or KAN-CEADO1004U; older volumes also
# use forms such as KAN-COEC10090G.
COURSE_CODE_RE = re.compile(r"\b(?:BA|KAN|DIP|EK|MA|PHD|HD)-[A-Z]{3,8}\d{4,5}[A-Z]\b")
COURSE_LINK_RE = re.compile(r'href="/?(\d{4}-\d{4})/([A-Z]+-[A-Z0-9]+)\.aspx')
VOLUME_RE = re.compile(r"^\d{4}/\d{4}$")
STUDY_BOARD_RE = re.compile(r"^[A-Za-z0-9ÆØÅæøå_-]{1,20}$")
FOLLOW_LINK_RE = re.compile(r"FollowLink\(event,\s*'([^']+)'\)")
# "Marta Boczon - Department of Economics (ECON)"
COORDINATOR_RE = re.compile(r"^(?P<name>.+?)\s+-\s+(?P<dept>.+?)(?:\s*\((?P<abbr>[^)]+)\))?$")


@dataclass
class Course:
    code: str
    volume: str
    url: str
    title: str = ""
    language: str = ""
    ects: float | None = None
    type: str = ""
    level: str = ""
    duration: str = ""
    start_time: str = ""
    study_board: str = ""
    programmes: list[str] = field(default_factory=list)
    coordinators: list[dict] = field(default_factory=list)
    departments: list[str] = field(default_factory=list)
    disciplines: list[str] = field(default_factory=list)
    learning_objectives: list[str] = field(default_factory=list)
    prerequisites: str = ""
    prerequisite_codes: list[str] = field(default_factory=list)
    content: str = ""
    teaching_methods: str = ""
    literature: list[str] = field(default_factory=list)
    last_updated: str = ""


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
class Client:
    """Small polite HTTP client: one session, a delay between requests, retries."""

    def __init__(self, delay: float = 1.5, timeout: float = 120, retries: int = 3):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        self.delay = delay
        self.timeout = timeout
        self.retries = retries
        self._last = 0.0

    def get(self, url: str) -> str:
        for attempt in range(1, self.retries + 1):
            wait = self.delay - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                resp = self.session.get(url, timeout=self.timeout)
                resp.raise_for_status()
                resp.encoding = "utf-8"
                return resp.text
            except requests.RequestException as exc:
                if attempt == self.retries:
                    raise
                print(f"  retry {attempt} for {url}: {exc}", file=sys.stderr)
                time.sleep(2 ** attempt)
        raise RuntimeError("unreachable")


def volume_dir(volume: str) -> str:
    """'2025/2026' -> '2025-2026', the form used in course URLs and data/raw."""
    return volume.replace("/", "-")


def current_volume(client: Client) -> str:
    """The volume the live catalogue shows, e.g. '2026/2027'."""
    soup = BeautifulSoup(client.get(f"{BASE_URL}/search.aspx?lang=en-GB"), "html.parser")
    field_ = soup.find("input", attrs={"name": re.compile(r"Volume$")})
    value = (field_.get("value") if field_ else "") or ""
    if not VOLUME_RE.match(value):
        raise RuntimeError("Could not read the current volume from the CBS catalogue")
    return value


def list_volumes(client: Client) -> list[str]:
    """All volumes, newest first: the current one plus the archive."""
    html = client.get(f"{BASE_URL}/ArchivedVolumes.aspx?lang=en-GB")
    archived = set(re.findall(r"ArchiveIndex\.aspx\?volume=(\d{4}/\d{4})", html))
    return sorted(archived | {current_volume(client)}, reverse=True)


def list_study_boards(client: Client, volume: str) -> list[dict]:
    """Study boards of a volume as [{'code', 'name'}]. Boards change over the years."""
    if not VOLUME_RE.match(volume):
        raise ValueError(f"Not a volume: {volume!r}")
    soup = BeautifulSoup(client.get(f"{BASE_URL}/ArchiveIndex.aspx?volume={volume}&lang=en-GB"), "html.parser")
    boards, seen = [], set()
    for a in soup.find_all("a", href=True):
        m = re.search(r"StudyBoard=([^&]+)&volume=", a["href"])
        name = clean(a.get_text(" "))
        if m and name and m.group(1) not in seen:
            seen.add(m.group(1))
            boards.append({"code": m.group(1), "name": name})
    return boards


def board_courses(client: Client, volume: str, board: str) -> list[tuple[str, str]]:
    """(volume_dir, code) pairs for every course a study board lists in a volume."""
    if not VOLUME_RE.match(volume) or not STUDY_BOARD_RE.match(board):
        raise ValueError("Invalid volume or study board")
    html = client.get(f"{BASE_URL}/ArchiveByStudyboard.aspx?StudyBoard={quote(board)}&volume={volume}&lang=en-GB")
    out = []
    for pair in COURSE_LINK_RE.findall(html):
        if pair not in out:
            out.append(pair)
    return out


def fetch_courses(client: Client | None, pairs: list[tuple[str, str]], lang: str = "en-GB",
                  refresh: bool = False, progress=None) -> list[Course]:
    """Download (or read from the cache) and parse each course page.
    progress(done, total, code, title) is called after each page."""
    courses = []
    for i, (vol, code) in enumerate(pairs, 1):
        html = fetch_course_html(client, vol, code, lang, refresh)
        course = parse_course(html, code, vol, course_url(vol, code, lang)) if html else None
        if course and course.title:
            courses.append(course)
        if progress:
            progress(i, len(pairs), code, course.title if course else "")
    return courses


def search_url(programme: str | None = None, keyword: str | None = None,
               language: str | None = None, discipline: str | None = None,
               lang: str = "en-GB") -> str:
    params = [f"lang={lang}"]
    if keyword:
        params.append("txtSearchKeyword=" + quote(keyword))
    if programme:
        params.append("level_programme=" + quote(programme))
    if discipline:
        params.append("type=" + quote(discipline))
    if language:
        params.append("teachingLanguage=" + quote(language))
    return f"{BASE_URL}/search.aspx?" + "&".join(params)


def course_url(volume: str, code: str, lang: str = "en-GB") -> str:
    return f"{BASE_URL}/{volume}/{code}.aspx?lang={lang}"


def parse_search_results(html: str) -> list[tuple[str, str]]:
    """Return (volume, code) pairs from a search results page."""
    out = []
    for path in FOLLOW_LINK_RE.findall(html):
        m = re.match(r"(\d{4}-\d{4})/([^/]+)\.aspx", path)
        if m and (m.group(1), m.group(2)) not in out:
            out.append((m.group(1), m.group(2)))
    return out


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _value_cell(label_td: Tag) -> Tag | None:
    """The value cell belonging to a label cell: same row, else the next row."""
    sib = label_td.find_next_sibling("td")
    if sib is not None:
        return sib
    row = label_td.find_parent("tr")
    nxt = row.find_next_sibling("tr") if row else None
    return nxt.find("td") if nxt else None


def _list_items(cell: Tag | None) -> list[str]:
    if cell is None:
        return []
    items = [clean(li.get_text(" ")) for li in cell.find_all("li")]
    return [i for i in items if i]


def _labelled_cells(soup: BeautifulSoup) -> dict[str, Tag]:
    """Map each label (first occurrence) to its value cell."""
    cells: dict[str, Tag] = {}
    for td in soup.find_all("td", class_=["label", "labelColspanTwoStyle"]):
        label = clean(td.get_text(" ")).rstrip(":")
        if label and label not in cells:
            value = _value_cell(td)
            if value is not None:
                cells[label] = value
    return cells


def parse_course(html: str, code: str, volume: str, url: str) -> Course:
    soup = BeautifulSoup(html, "html.parser")
    cells = _labelled_cells(soup)

    def text(label: str) -> str:
        cell = cells.get(label)
        return clean(cell.get_text(" ")) if cell is not None else ""

    course = Course(code=code, volume=volume, url=url)
    course.title = text("English Title")
    if not course.title:
        h1 = soup.find("h1", string=lambda t: t and code in t)
        course.title = clean(h1.get_text(" ").split(code, 1)[-1]) if h1 else ""
    course.language = text("Language")
    m = re.search(r"([\d.,]+)\s*ECTS", text("Course ECTS"))
    course.ects = float(m.group(1).replace(",", ".")) if m else None
    course.type = text("Type")
    course.level = text("Level")
    course.duration = text("Duration")
    course.start_time = text("Start time of the course")
    course.study_board = text("Study board")
    prog_cell = cells.get("Programme")
    course.programmes = _list_items(prog_cell) or ([text("Programme")] if text("Programme") else [])

    for item in _list_items(cells.get("Course coordinator")):
        cm = COORDINATOR_RE.match(item)
        if cm:
            course.coordinators.append({
                "name": cm.group("name"),
                "department": cm.group("dept"),
                "department_abbr": cm.group("abbr") or "",
            })
        else:
            # Lines such as "Course responsible" are role headings, not people.
            continue
    course.departments = sorted({c["department_abbr"] or c["department"] for c in course.coordinators})
    course.disciplines = _list_items(cells.get("Main academic disciplines"))

    lo_list = soup.find("ul", class_="LearningObjectivesBulletList")
    course.learning_objectives = _list_items(lo_list) if lo_list else []
    course.prerequisites = text("Course prerequisites")
    course.prerequisite_codes = sorted(set(COURSE_CODE_RE.findall(course.prerequisites)) - {code})
    content_label = next((k for k in cells if k.startswith("Course content")), None)
    course.content = text(content_label) if content_label else ""
    course.teaching_methods = text("Description of the teaching methods") or text("Teaching methods")
    course.literature = _list_items(cells.get("Expected literature"))
    lu = soup.find(id="lastUpdated")
    if lu:
        m = re.search(r"\d{2}-\d{2}-\d{4}", lu.get_text())
        course.last_updated = m.group(0) if m else ""
    return course


# --------------------------------------------------------------------------- #
# Pipeline
# --------------------------------------------------------------------------- #
def fetch_course_html(client: Client | None, volume: str, code: str, lang: str,
                      refresh: bool = False) -> str | None:
    path = RAW_DIR / volume / f"{code}.html"
    if path.exists() and not refresh:
        return path.read_text(encoding="utf-8")
    if client is None:
        return None
    html = client.get(course_url(volume, code, lang))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    return html


def scrape(programme: str, lang: str = "en-GB", follow_prereqs: bool = False,
           offline: bool = False, refresh: bool = False, delay: float = 1.5) -> list[Course]:
    client = None if offline else Client(delay=delay)
    index_path = RAW_DIR / f"search_{re.sub(r'[^A-Za-z0-9]+', '_', programme)}.json"

    if offline:
        pairs = [tuple(p) for p in json.loads(index_path.read_text(encoding="utf-8"))]
    else:
        print(f"Searching programme {programme} ...", file=sys.stderr)
        pairs = parse_search_results(client.get(search_url(programme=programme, lang=lang)))
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(json.dumps(pairs), encoding="utf-8")
    print(f"Found {len(pairs)} courses", file=sys.stderr)

    courses: dict[str, Course] = {}
    queue = list(pairs)
    in_programme = {code for _, code in pairs}
    while queue:
        volume, code = queue.pop(0)
        if code in courses:
            continue
        html = fetch_course_html(client, volume, code, lang, refresh)
        if html is None:
            print(f"  missing cached page for {code}", file=sys.stderr)
            continue
        course = parse_course(html, code, volume, course_url(volume, code, lang))
        if not course.title:
            print(f"  {code}: page has no course data (not offered this volume?)", file=sys.stderr)
            continue
        courses[code] = course
        print(f"  {code}  {course.title}", file=sys.stderr)
        if follow_prereqs and code in in_programme:
            queue.extend((volume, c) for c in course.prerequisite_codes if c not in courses)
    return list(courses.values())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--programme", default="KAN¤MScECFI",
                    help="Programme value from the catalogue search form (default: MSc in Economics and Finance)")
    ap.add_argument("--lang", default="en-GB", help="Page language: en-GB or da-DK")
    ap.add_argument("--follow-prereqs", action="store_true",
                    help="Also fetch courses whose codes appear in the prerequisites")
    ap.add_argument("--offline", action="store_true", help="Only use cached HTML in data/raw")
    ap.add_argument("--refresh", action="store_true", help="Re-download pages even if cached")
    ap.add_argument("--delay", type=float, default=1.5, help="Seconds between requests")
    ap.add_argument("--out", type=Path, help="Output JSON path")
    args = ap.parse_args(argv)

    courses = scrape(args.programme, args.lang, args.follow_prereqs, args.offline, args.refresh, args.delay)
    out = args.out or PROCESSED_DIR / f"courses_{re.sub(r'[^A-Za-z0-9]+', '_', args.programme)}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps([asdict(c) for c in courses], ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {len(courses)} courses to {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
