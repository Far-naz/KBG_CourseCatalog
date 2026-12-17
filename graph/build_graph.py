"""Build the course–concept knowledge graph of a course catalogue.

    python -m graph.build_graph                      # every catalogue in data/catalogues/
    python -m graph.build_graph --catalogue <id>     # one catalogue

Catalogues are created with scraper/catalogues.py or the data app
(python -m app.server). This reads the concept vocabulary (graph/concepts.yaml),
finds concepts in each course's learning objectives, content and prerequisites,
and labels every match:

    TEACHES   the course covers the concept (objectives, content)
    APPLIES   an objective uses the concept as a tool ("Apply ...", "Estimate ...")
    REQUIRES  the course expects the concept to be known already (prerequisites,
              or content sentences such as "builds on ..."); negated sentences
              such as "Knowledge of R is not required" are skipped

Concepts are linked to each other by BROADER (hypothesis testing -> inferential
statistics) and BUILDS_ON (linear regression -> inferential statistics).

Writes, for catalogue <id>:
    data/catalogues/<id>/graph.json            node-link JSON (networkx; graph/query.py)
    data/catalogues/<id>/graph.graphml         for Gephi, yEd, Cytoscape
    data/catalogues/<id>/concept_matches.csv   one row per match with the evidence sentence
    app/catalogues/<id>.js                     data for the course board (app/index.html)
    app/catalogues/index.js                    the list of catalogues for the board
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import defaultdict
from pathlib import Path

import networkx as nx
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
CONCEPTS_FILE = REPO_ROOT / "graph" / "concepts.yaml"
CATALOGUE_DIR = REPO_ROOT / "data" / "catalogues"
APP_CATALOGUE_DIR = REPO_ROOT / "app" / "catalogues"

# Objective verbs that mean "use it as a tool" rather than "learn it".
APPLY_VERBS = re.compile(
    r"^(?:\d+\)\s*)?(?:be able to\s+|ability to\s+|the student should be able to\s+)?"
    r"(?:apply|use|perform|implement|estimate|conduct|solve|compute|run|work with|carry out|"
    r"answer|build|select,? estimate|set-up|individually set-up|harness|take control)\b",
    re.I,
)
# Sentences in content/objectives that describe prior knowledge.
PRIOR_KNOWLEDGE = re.compile(
    r"builds? on|expected to (?:have|possess|know|be familiar)|assumed|presuppose|"
    r"familiar with|prior knowledge|prerequisite|required to have|knowledge similar to",
    re.I,
)
NEGATION = re.compile(
    r"not required|not necessary|do(?:es)? not need|don't need|need not|from scratch|"
    r"no (?:\w+ ){0,4}(?:knowledge|experience)\b[^.]*required|not a requirement",
    re.I,
)
# Sentences that point to *later* courses ("prepares you for ... Derivatives")
# describe other courses, not this one.
FORWARD_REFERENCE = re.compile(
    r"following courses|later courses|subsequent courses|courses like|prepares? (?:\w+ )?for|"
    r"foundation for (?:later|subsequent|the following)",
    re.I,
)
# Programme names ("MSc in Advanced Economics and Finance") would otherwise
# match concepts such as Finance; remove them before matching.
PROGRAMME_NAMES = re.compile(
    r"(?:MSc|Master of Science|BSc|Bachelor of Science)?\s*(?:in\s+)?(?:the\s+)?"
    r"(?:(?:Advanced|Applied)\s+)?Economics and (?:Business Administration|Finance)"
    r"(?:\s*[–-]\s*(?:Advanced|Applied) Economics and Finance)?",
    re.I,
)
SENTENCE_SPLIT = re.compile(r"(?<=[.;:!?])\s+(?=[A-Z0-9\"“(])|\s+•\s+|\s+\d\.\s+")

# Names for tracks the course codes alone cannot name; a catalogue can also
# set its own in catalogue.json ("tracks": {"<code prefix>": "<name>"}).
KNOWN_TRACKS = {
    "KAN-CEAD": "Advanced Economics and Finance",
    "KAN-CEAP": "Applied Economics and Finance",
}
# Stages order a catalogue's courses on the board: prerequisites, the core
# (mandatory) courses by semester, the thesis, then electives (any semester).
BACHELOR_PREREQ, OTHER_PREREQ, CORE_NO_SEMESTER, ELECTIVE, THESIS = 0, 9, 60, 50, 100
CORE_STAGES = set(range(1, 9)) | {CORE_NO_SEMESTER, THESIS}


def stage_label(stage: int) -> str:
    if 1 <= stage <= 8:
        return f"{stage}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(stage, 'th') } semester"
    return {BACHELOR_PREREQ: "Bachelor (prerequisite)", OTHER_PREREQ: "Other programme (prerequisite)",
            CORE_NO_SEMESTER: "Core (semester not stated)", ELECTIVE: "Electives (any semester)",
            THESIS: "Thesis"}.get(stage, "Other")


# --------------------------------------------------------------------------- #
# Vocabulary
# --------------------------------------------------------------------------- #
def alias_pattern(alias: str) -> str:
    if alias.startswith("re:"):
        return alias[3:]
    words = [re.escape(w) for w in re.split(r"[\s-]+", alias.strip())]
    body = r"[\s-]+".join(words)
    plural = "" if alias.endswith("s") or not alias[-1].isalpha() else r"(?:s|es)?"
    return rf"(?<![\w-]){body}{plural}(?![\w-])"


def load_concepts(path: Path = CONCEPTS_FILE) -> list[dict]:
    concepts = yaml.safe_load(path.read_text(encoding="utf-8"))
    ids = {c["id"] for c in concepts}
    for c in concepts:
        for field in ("broader", "builds_on"):
            for other in c.get(field, []):
                if other not in ids:
                    raise ValueError(f"{c['id']}: unknown {field} concept {other!r}")
        flags = 0 if c.get("case_sensitive") else re.I
        c["_re"] = re.compile("|".join(f"(?:{alias_pattern(a)})" for a in c["aliases"]), flags)
    return concepts


# --------------------------------------------------------------------------- #
# Course helpers
# --------------------------------------------------------------------------- #
def course_stage(course: dict) -> int:
    """Where a course sits on the board.

    Courses outside the selection (added because a selected course names them
    as a prerequisite) are prerequisites. Mandatory courses are core courses: a
    thesis or bachelor project is the thesis; otherwise the semester is the
    digit after the "O" (obligatorisk) in codes such as KAN-CEADO2004U. Other
    courses are electives, which can be taken at different points."""
    code = course["code"]
    if not course.get("in_scope", True):
        return BACHELOR_PREREQ if code.startswith("BA-") else OTHER_PREREQ
    if not (course.get("type") or "").startswith(("Mandatory", "Obligatorisk")):
        return ELECTIVE
    if re.search(r"thesis|bachelor project|bachelor's project|bachelorprojekt|speciale", course["title"], re.I):
        return THESIS
    m = re.match(r"^[A-Z]+-[A-Z]{4}O(\d)", code)
    return int(m.group(1)) if m and 1 <= int(m.group(1)) <= 8 else CORE_NO_SEMESTER


def detect_tracks(courses: list[dict], manifest: dict | None = None) -> dict[str, str]:
    """Tracks of a catalogue as {code prefix: name}.

    Taken from the catalogue's settings if given; otherwise, when the core
    courses fall into two or more code groups (e.g. KAN-CEAD... and
    KAN-CEAP...) of at least two courses each, each group is a track, named
    from KNOWN_TRACKS, else by the programme only that group's courses list,
    else by the code prefix. Electives get no track: they are open to all."""
    if manifest and manifest.get("tracks"):
        return dict(manifest["tracks"])
    groups: dict[str, list[dict]] = defaultdict(list)
    for c in courses:
        if course_stage(c) in CORE_STAGES:
            groups[c["code"][:8]].append(c)
    groups = {k: v for k, v in groups.items() if len(v) >= 2}
    if len(groups) < 2:
        return {}
    names = {}
    for prefix, cs in groups.items():
        progs = set.intersection(*(set(c.get("programmes") or []) for c in cs)) if cs else set()
        others = set().union(*(set(c.get("programmes") or []) for p2, c2 in groups.items() if p2 != prefix for c in c2))
        own = sorted(progs - others)
        names[prefix] = KNOWN_TRACKS.get(prefix) or (own[0] if own else prefix)
    return names


def course_track(course: dict, tracks: dict[str, str]) -> str:
    """The track of a core course; electives and prerequisites have none."""
    if course_stage(course) not in CORE_STAGES:
        return ""
    return next((name for prefix, name in tracks.items() if course["code"].startswith(prefix)), "")


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE_SPLIT.split(text or "") if len(s.strip()) > 3]


def segments(course: dict):
    """Yield (source, sentence) pairs to search for concepts."""
    for obj in course["learning_objectives"]:
        yield "objective", obj
    for s in sentences(course["content"]):
        yield "content", s
    for s in sentences(course["prerequisites"]):
        yield "prerequisites", s


def role_for(source: str, sentence: str) -> str | None:
    if FORWARD_REFERENCE.search(sentence):
        return None
    if source == "prerequisites":
        return None if NEGATION.search(sentence) else "REQUIRES"
    if PRIOR_KNOWLEDGE.search(sentence):
        return None if NEGATION.search(sentence) else "REQUIRES"
    if source == "objective" and APPLY_VERBS.search(sentence):
        return "APPLIES"
    return "TEACHES"


# --------------------------------------------------------------------------- #
# Extraction and graph
# --------------------------------------------------------------------------- #
def extract_matches(courses: list[dict], concepts: list[dict]) -> list[dict]:
    rows = []
    for course in courses:
        for source, sentence in segments(course):
            role = role_for(source, sentence)
            if role is None:
                continue
            text = PROGRAMME_NAMES.sub(" ", sentence)
            for c in concepts:
                m = c["_re"].search(text)
                if m:
                    rows.append({
                        "course": course["code"],
                        "course_title": course["title"],
                        "concept": c["id"],
                        "concept_label": c["label"],
                        "role": role,
                        "source": source,
                        "matched": m.group(0),
                        "evidence": sentence,
                    })
    return rows


def build_graph(courses: list[dict], concepts: list[dict], matches: list[dict],
                tracks: dict[str, str] | None = None) -> nx.MultiDiGraph:
    tracks = tracks or {}
    g = nx.MultiDiGraph()
    known = {c["code"] for c in courses}

    for c in concepts:
        g.add_node(f"concept:{c['id']}", kind="Concept", label=c["label"], group=c["group"],
                   aliases=c["aliases"])
    for c in concepts:
        for parent in c.get("broader", []):
            g.add_edge(f"concept:{c['id']}", f"concept:{parent}", key="BROADER", type="BROADER")
        for dep in c.get("builds_on", []):
            g.add_edge(f"concept:{c['id']}", f"concept:{dep}", key="BUILDS_ON", type="BUILDS_ON")

    for course in courses:
        cid = f"course:{course['code']}"
        stage = course_stage(course)
        track = course_track(course, tracks)
        g.add_node(cid, kind="Course", label=course["title"], code=course["code"],
                   ects=course["ects"], course_type=course["type"], level=course["level"],
                   start_time=course["start_time"], stage=stage, stage_label=stage_label(stage),
                   track=track, in_scope=course.get("in_scope", True), departments=course["departments"],
                   url=course["url"], learning_objectives=course["learning_objectives"])
        for prog in course["programmes"]:
            pid = f"programme:{prog}"
            g.add_node(pid, kind="Programme", label=prog)
            g.add_edge(cid, pid, key="PART_OF", type="PART_OF")
        if track:
            tid = f"track:{track}"
            g.add_node(tid, kind="Track", label=track)
            g.add_edge(cid, tid, key="IN_TRACK", type="IN_TRACK")
        for dept in course["coordinators"]:
            did = f"department:{dept['department_abbr'] or dept['department']}"
            g.add_node(did, kind="Department", label=dept["department"],
                       abbr=dept["department_abbr"])
            if not g.has_edge(cid, did, key="COORDINATED_BY"):
                g.add_edge(cid, did, key="COORDINATED_BY", type="COORDINATED_BY")
        for disc in course["disciplines"]:
            xid = f"discipline:{disc}"
            g.add_node(xid, kind="Discipline", label=disc)
            g.add_edge(cid, xid, key="IN_DISCIPLINE", type="IN_DISCIPLINE")
        for pre in course["prerequisite_codes"]:
            if pre in known:
                g.add_edge(cid, f"course:{pre}", key="PREREQUISITE", type="PREREQUISITE")

    grouped: dict[tuple, list[dict]] = defaultdict(list)
    for m in matches:
        grouped[(m["course"], m["concept"], m["role"])].append(m)
    for (course, concept, role), ms in grouped.items():
        g.add_edge(f"course:{course}", f"concept:{concept}", key=role, type=role,
                   count=len(ms), sources=sorted({m["source"] for m in ms}),
                   evidence=[m["evidence"] for m in ms][:5])
    return g


def to_graphml_safe(g: nx.MultiDiGraph) -> nx.MultiDiGraph:
    """GraphML only stores scalars: join lists into strings."""
    h = g.copy()
    for _, data in h.nodes(data=True):
        for k, v in list(data.items()):
            if isinstance(v, list):
                data[k] = " | ".join(map(str, v))
            elif v is None:
                data[k] = ""
    for *_, data in h.edges(keys=True, data=True):
        for k, v in list(data.items()):
            if isinstance(v, list):
                data[k] = " | ".join(map(str, v))
    return h


def export_app_data(courses: list[dict], concepts: list[dict], matches: list[dict], path: Path,
                    manifest: dict, tracks: dict[str, str]) -> None:
    """Write the data the course board needs as a JS file, so app/index.html
    opens straight from disk without a web server. Coordinator names are left out."""
    known = {c["code"] for c in courses}
    links: dict[tuple, list[str]] = defaultdict(list)
    for m in matches:
        ev = links[(m["course"], m["concept"], m["role"])]
        if m["evidence"] not in ev:
            ev.append(m["evidence"])
    stages = sorted({course_stage(c) for c in courses})
    data = {
        "catalogue": {k: manifest.get(k) for k in ("id", "name", "volume", "study_board", "programmes",
                                                  "disciplines", "fetched_at", "programmes_listed")},
        "stages": {str(s): stage_label(s) for s in stages},
        "tracks": list(dict.fromkeys(tracks.values())),
        "concepts": [
            {
                "id": c["id"], "label": c["label"], "group": c["group"],
                "aliases": [a for a in c["aliases"] if not a.startswith("re:")],
                "broader": c.get("broader", []), "builds_on": c.get("builds_on", []),
            }
            for c in concepts
        ],
        "courses": [
            {
                "code": c["code"], "title": c["title"], "ects": c["ects"], "type": c["type"],
                "start_time": c["start_time"], "stage": course_stage(c), "track": course_track(c, tracks),
                "in_scope": c.get("in_scope", True), "departments": c["departments"],
                "url": c["url"], "prerequisites": [p for p in c["prerequisite_codes"] if p in known],
                "learning_objectives": c["learning_objectives"],
            }
            for c in courses
        ],
        "links": [
            {"course": course, "concept": concept, "role": role, "evidence": ev[:5]}
            for (course, concept, role), ev in links.items()
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    cid = json.dumps(manifest["id"])
    path.write_text("// Generated by graph/build_graph.py - do not edit by hand.\n"
                    "window.KBG_CATALOGUE_DATA = window.KBG_CATALOGUE_DATA || {};\n"
                    f"window.KBG_CATALOGUE_DATA[{cid}] = " + json.dumps(data, ensure_ascii=False) + ";\n",
                    encoding="utf-8")


def write_app_index() -> None:
    """app/catalogues/index.js: the catalogues the board can show, newest year first."""
    from scraper.catalogues import list_catalogues
    items = [{k: m.get(k) for k in ("id", "name", "volume", "course_count", "fetched_at")}
             for m in list_catalogues() if (APP_CATALOGUE_DIR / f"{m['id']}.js").exists()]
    APP_CATALOGUE_DIR.mkdir(parents=True, exist_ok=True)
    (APP_CATALOGUE_DIR / "index.js").write_text(
        "// Generated by graph/build_graph.py - do not edit by hand.\n"
        "window.KBG_CATALOGUES = " + json.dumps(items, ensure_ascii=False, indent=1) + ";\n", encoding="utf-8")


def build_catalogue(cid: str, concepts: list[dict] | None = None, quiet: bool = False) -> nx.MultiDiGraph:
    """Build the graph and the board data of one saved catalogue."""
    from scraper.catalogues import load_catalogue, catalogue_path
    manifest, courses = load_catalogue(cid)
    concepts = concepts or load_concepts()
    tracks = detect_tracks(courses, manifest)
    matches = extract_matches(courses, concepts)
    g = build_graph(courses, concepts, matches, tracks)

    outdir = catalogue_path(cid)
    with open(outdir / "concept_matches.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(matches[0].keys()) if matches else ["course"])
        w.writeheader()
        w.writerows(matches)
    try:  # networkx >= 3.4 takes `edges`; older versions always use "links"
        data = nx.node_link_data(g, edges="links")
    except TypeError:
        data = nx.node_link_data(g)
    (outdir / "graph.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    nx.write_graphml(to_graphml_safe(g), outdir / "graph.graphml")
    export_app_data(courses, concepts, matches, APP_CATALOGUE_DIR / f"{cid}.js", manifest, tracks)
    write_app_index()

    if not quiet:
        kinds, etypes = defaultdict(int), defaultdict(int)
        for _, d in g.nodes(data=True):
            kinds[d["kind"]] += 1
        for *_, d in g.edges(data=True):
            etypes[d["type"]] += 1
        used = {m["concept"] for m in matches}
        print(f"{cid}: {len(courses)} courses, tracks: {', '.join(tracks.values()) or 'none'}")
        print(f"  Nodes: {dict(kinds)}")
        print(f"  Edges: {dict(etypes)}")
        print(f"  Concepts found in at least one course: {len(used)} of {len(concepts)}")
    return g


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalogue", action="append", help="Catalogue id (repeatable); default: all")
    args = ap.parse_args(argv)

    from scraper.catalogues import list_catalogues
    ids = args.catalogue or [m["id"] for m in list_catalogues()]
    if not ids:
        print("No catalogues yet: add one with `python -m scraper.catalogues add ...` or the data app.")
        return 1
    concepts = load_concepts()
    for cid in ids:
        build_catalogue(cid, concepts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
