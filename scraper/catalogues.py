"""Course catalogues: one study board in one year, optionally narrowed to some
programmes or academic disciplines, saved with everything needed to rebuild
or refresh it.

Each catalogue lives in data/catalogues/<id>/:
    catalogue.json   settings and summary (the "manifest")
    courses.json     parsed course records; "in_scope" marks the selected
                     courses, the rest are prerequisites named in them
    graph.json, graph.graphml, concept_matches.csv   written by graph/build_graph.py
and the web page's copy is app/catalogues/<id>.js (listed in app/catalogues/index.js).

Command line (run from the repository root; PowerShell or any shell):

    python -m scraper.catalogues volumes
    python -m scraper.catalogues boards --volume 2025/2026
    python -m scraper.catalogues add --volume 2025/2026 --study-board KAN-FOEM \\
        --programme "MSc in Economics and Finance" --follow-prereqs
    python -m scraper.catalogues list
    python -m scraper.catalogues refresh <id>
    python -m scraper.catalogues remove <id>

The data app (python -m app.server) does the same from a web page.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from scraper.cbs_catalog import (REPO_ROOT, STUDY_BOARD_RE, VOLUME_RE, Client, board_courses,
                                 fetch_courses, list_study_boards, list_volumes, volume_dir)

CATALOGUE_DIR = REPO_ROOT / "data" / "catalogues"
APP_CATALOGUE_DIR = REPO_ROOT / "app" / "catalogues"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower().replace("ø", "o").replace("æ", "ae").replace("å", "aa")).strip("-")
    return s[:80] or "catalogue"


def catalogue_path(cid: str) -> Path:
    if not ID_RE.match(cid):
        raise ValueError(f"Invalid catalogue id: {cid!r}")
    return CATALOGUE_DIR / cid


def list_catalogues() -> list[dict]:
    out = []
    for p in sorted(CATALOGUE_DIR.glob("*/catalogue.json")):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    return sorted(out, key=lambda m: (m.get("volume", ""), m.get("name", "")), reverse=True)


def load_catalogue(cid: str) -> tuple[dict, list[dict]]:
    d = catalogue_path(cid)
    return (json.loads((d / "catalogue.json").read_text(encoding="utf-8")),
            json.loads((d / "courses.json").read_text(encoding="utf-8")))


def summarise(courses: list[dict]) -> dict:
    """Programmes and disciplines found in fetched courses, with counts."""
    progs, discs = Counter(), Counter()
    for c in courses:
        progs.update(set(c.get("programmes") or []))
        discs.update(set(c.get("disciplines") or []))
    return {
        "courses": len(courses),
        "programmes": [{"name": k, "count": v} for k, v in progs.most_common()],
        "disciplines": [{"name": k, "count": v} for k, v in discs.most_common()],
        "programmes_listed": bool(progs),
    }


def select(courses: list[dict], programmes: list[str], disciplines: list[str]) -> list[dict]:
    """Courses in any of the programmes (if given) and any of the disciplines (if given)."""
    out = []
    for c in courses:
        if programmes and not set(c.get("programmes") or []) & set(programmes):
            continue
        if disciplines and not set(c.get("disciplines") or []) & set(disciplines):
            continue
        out.append(c)
    return out


def fetch_board(client: Client, volume: str, board: str, refresh: bool = False, progress=None) -> list[dict]:
    """Every course a study board lists in a volume, as dicts (pages cached in data/raw)."""
    pairs = board_courses(client, volume, board)
    return [asdict(c) for c in fetch_courses(client, pairs, refresh=refresh, progress=progress)]


def save_catalogue(client: Client, volume: str, board: dict, programmes: list[str] | None = None,
                   disciplines: list[str] | None = None, name: str | None = None,
                   follow_prereqs: bool = True, refresh: bool = False, cid: str | None = None,
                   progress=None) -> dict:
    """Fetch (or reuse cached pages), select, add prerequisites, save and build the graph.
    board is {'code', 'name'}. Returns the manifest."""
    if not VOLUME_RE.match(volume) or not STUDY_BOARD_RE.match(board["code"]):
        raise ValueError("Invalid volume or study board")
    programmes, disciplines = list(programmes or []), list(disciplines or [])
    courses = fetch_board(client, volume, board["code"], refresh=refresh, progress=progress)
    scope = select(courses, programmes, disciplines)
    if not scope:
        raise ValueError("No course matches the chosen programmes and disciplines")
    for c in scope:
        c["in_scope"] = True

    extra = []
    if follow_prereqs:
        have = {c["code"] for c in scope}
        wanted = sorted({p for c in scope for p in c["prerequisite_codes"]} - have)
        pairs = [(volume_dir(volume), code) for code in wanted]
        if progress and pairs:
            progress(0, len(pairs), "", "prerequisite courses")
        for course in fetch_courses(client, pairs, refresh=refresh, progress=progress):
            d = asdict(course)
            d["in_scope"] = False
            extra.append(d)

    if not name:
        parts = programmes or disciplines or [board["name"].replace("Study Board for ", "")]
        name = f"{' + '.join(parts)} {volume}"
    cid = cid or slugify(name)
    d = catalogue_path(cid)
    d.mkdir(parents=True, exist_ok=True)
    manifest = {
        "id": cid, "name": name, "volume": volume,
        "study_board": {"code": board["code"], "name": board["name"]},
        "programmes": programmes, "disciplines": disciplines, "follow_prereqs": follow_prereqs,
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "course_count": len(scope), "prerequisite_count": len(extra),
        "programmes_listed": any(c.get("programmes") for c in courses),
    }
    old = d / "catalogue.json"
    if old.exists():   # keep settings a person added by hand, e.g. track names
        prev = json.loads(old.read_text(encoding="utf-8"))
        for key in ("tracks",):
            if key in prev:
                manifest[key] = prev[key]
    (d / "courses.json").write_text(json.dumps(scope + extra, ensure_ascii=False, indent=2), encoding="utf-8")
    old.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    from graph.build_graph import build_catalogue   # local import: graph depends on networkx
    build_catalogue(cid)
    return manifest


def refresh_catalogue(client: Client, cid: str, progress=None) -> dict:
    """Download a saved catalogue again with its saved settings."""
    m, _ = load_catalogue(cid)
    return save_catalogue(client, m["volume"], m["study_board"], m["programmes"], m["disciplines"],
                          m["name"], m["follow_prereqs"], refresh=True, cid=cid, progress=progress)


def remove_catalogue(cid: str) -> None:
    shutil.rmtree(catalogue_path(cid), ignore_errors=True)
    (APP_CATALOGUE_DIR / f"{cid}.js").unlink(missing_ok=True)
    from graph.build_graph import write_app_index
    write_app_index()


# --------------------------------------------------------------------------- #
# Command line
# --------------------------------------------------------------------------- #
def _print_progress(done, total, code, title):
    if code:
        print(f"  [{done}/{total}] {code}  {title}", file=sys.stderr)
    elif title:
        print(f"Fetching {total} {title} ...", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--delay", type=float, default=1.5, help="Seconds between requests to CBS")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("volumes", help="List catalogue years")
    b = sub.add_parser("boards", help="List the study boards of a year")
    b.add_argument("--volume", required=True)
    a = sub.add_parser("add", help="Fetch a study board and save a catalogue")
    a.add_argument("--volume", required=True, help="e.g. 2025/2026")
    a.add_argument("--study-board", required=True, help="Study board code, e.g. KAN-FOEM (see 'boards')")
    a.add_argument("--programme", action="append", default=[], help="Keep courses of this programme (repeatable)")
    a.add_argument("--discipline", action="append", default=[], help="Keep courses of this discipline (repeatable)")
    a.add_argument("--name", help="Catalogue name (default: from programme and year)")
    a.add_argument("--follow-prereqs", action="store_true", help="Add courses named in prerequisites")
    a.add_argument("--refresh", action="store_true", help="Download pages again even if cached")
    s = sub.add_parser("summary", help="Fetch a study board and show its programmes and disciplines")
    s.add_argument("--volume", required=True)
    s.add_argument("--study-board", required=True)
    sub.add_parser("list", help="List saved catalogues")
    r = sub.add_parser("refresh", help="Download a saved catalogue again")
    r.add_argument("id")
    d = sub.add_parser("remove", help="Delete a saved catalogue")
    d.add_argument("id")
    args = ap.parse_args(argv)
    client = Client(delay=args.delay)

    if args.cmd == "volumes":
        print("\n".join(list_volumes(client)))
    elif args.cmd == "boards":
        for bd in list_study_boards(client, args.volume):
            print(f"{bd['code']:<12} {bd['name']}")
    elif args.cmd == "summary":
        info = summarise(fetch_board(client, args.volume, args.study_board, progress=_print_progress))
        print(f"{info['courses']} courses")
        print("Programmes:" if info["programmes_listed"] else "Programmes: not listed on the pages of this year")
        for p in info["programmes"]:
            print(f"  {p['count']:>3}  {p['name']}")
        print("Disciplines:")
        for p in info["disciplines"]:
            print(f"  {p['count']:>3}  {p['name']}")
    elif args.cmd == "add":
        boards = {bd["code"]: bd for bd in list_study_boards(client, args.volume)}
        if args.study_board not in boards:
            print(f"No study board {args.study_board!r} in {args.volume}; see 'boards'.", file=sys.stderr)
            return 1
        m = save_catalogue(client, args.volume, boards[args.study_board], args.programme, args.discipline,
                           args.name, args.follow_prereqs, args.refresh, progress=_print_progress)
        print(f"Saved catalogue {m['id']}: {m['course_count']} courses + {m['prerequisite_count']} prerequisites")
    elif args.cmd == "list":
        for m in list_catalogues():
            print(f"{m['id']:<50} {m['course_count']:>3} courses  fetched {m['fetched_at'][:10]}  {m['name']}")
    elif args.cmd == "refresh":
        m = refresh_catalogue(client, args.id, progress=_print_progress)
        print(f"Refreshed {m['id']}: {m['course_count']} courses + {m['prerequisite_count']} prerequisites")
    elif args.cmd == "remove":
        remove_catalogue(args.id)
        print(f"Removed {args.id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
