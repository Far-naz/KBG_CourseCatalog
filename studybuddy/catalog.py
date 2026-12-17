"""Bridge to the CBS course catalogue knowledge graph (graph/, data/processed/).

The catalogue says, for every course of the programme, which concepts it
TEACHES, APPLIES and REQUIRES, and how concepts build on each other. This
module turns that into StudyBuddy course packs, so a student can study any
real CBS course without anyone writing a course.yaml first:

* ``concepts``        one pack holding the whole concept vocabulary
                      (79 concepts; prerequisites = BUILDS_ON).
* ``<CBS course code>`` e.g. ``KAN-CEADO1004U``: one pack per catalogue course.
                      Its topics are the concepts it requires, teaches and
                      applies, stored as ``concepts.<id>``.

Because CBS course topics point into the shared ``concepts`` pack, mastery is
kept per concept: proving you know hypothesis testing in one course counts in
every later course that uses it. Hand-written packs in ``courses/`` join in
by tagging topics with ``concepts: [...]``.

The data file is written by ``python -m graph.build_graph``.
"""
from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from . import storage

CATALOG_FILE = Path(os.environ.get("STUDYBUDDY_CATALOG",
                                   storage.ROOT / "data" / "processed" / "catalog.json"))
CONCEPT_COURSE = "concepts"
ROLE_ORDER = {"REQUIRES": 0, "TEACHES": 1, "APPLIES": 2}  # display order in a pack
ROLE_PRIORITY = {"REQUIRES": 0, "APPLIES": 1, "TEACHES": 2}  # which role wins if a course has several
ROLE_WORDS = {"REQUIRES": "expects you to know", "TEACHES": "teaches", "APPLIES": "applies"}
# Order in which a student meets the stages of the programme.
STAGE_ORDER = [0, 9, 1, 2, 3, 4]

# Concept -> the self-rated foundation (profile.FOUNDATIONS) that sets its starting mastery.
FOUNDATION_BY_CONCEPT = {"linear_algebra": "linear_algebra", "calculus": "calculus",
                         "optimization": "optimization", "mathematics": "calculus"}
FOUNDATION_BY_GROUP = {"statistics": "probability_statistics", "econometrics": "probability_statistics",
                       "programming": "programming", "data science": "programming"}


@lru_cache(maxsize=4)
def _load(path: str, mtime: float) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    data["_concepts"] = {c["id"]: c for c in data["concepts"]}
    data["_courses"] = {c["code"]: c for c in data["courses"]}
    by_course, by_concept = defaultdict(list), defaultdict(list)
    for link in data["links"]:
        by_course[link["course"]].append(link)
        by_concept[link["concept"]].append(link)
    data["_by_course"], data["_by_concept"] = dict(by_course), dict(by_concept)
    return data


def available() -> bool:
    return CATALOG_FILE.exists()


def data() -> dict:
    if not available():
        raise FileNotFoundError(f"{CATALOG_FILE} not found. Run: python -m graph.build_graph")
    return _load(str(CATALOG_FILE), CATALOG_FILE.stat().st_mtime)


def concepts() -> dict[str, dict]:
    return data()["_concepts"] if available() else {}


def catalog_courses() -> dict[str, dict]:
    return data()["_courses"] if available() else {}


def course_links(code: str) -> list[dict]:
    return data()["_by_course"].get(code, [])


def concept_links(concept_id: str) -> list[dict]:
    return data()["_by_concept"].get(concept_id, [])


def stage_label(stage: int) -> str:
    return data()["stages"].get(str(stage), str(stage))


def is_catalog_course(course_id: str) -> bool:
    return course_id == CONCEPT_COURSE or course_id in catalog_courses()


def concept_key(concept_id: str) -> str:
    return f"{CONCEPT_COURSE}.{concept_id}"


def concept_of(topic_key: str) -> str | None:
    """'concepts.time_series' -> 'time_series'; anything else -> None."""
    prefix = CONCEPT_COURSE + "."
    return topic_key[len(prefix):] if topic_key.startswith(prefix) else None


def foundation_for(concept_id: str) -> str | None:
    c = concepts().get(concept_id, {})
    if concept_id in FOUNDATION_BY_CONCEPT:
        return FOUNDATION_BY_CONCEPT[concept_id]
    return FOUNDATION_BY_GROUP.get(c.get("group", ""))


def track_key(track_name: str | None) -> str:
    """'Advanced Economics and Finance' -> 'advanced'."""
    return (track_name or "").split()[0].lower() if track_name else ""


def in_track(course: dict, track: str | None) -> bool:
    """Core courses belong to one track; electives and prerequisite courses to both."""
    return not track or not course.get("track") or track_key(course["track"]) == track_key(track)


# ------------------------------------------------------------ course packs ---

def _evidence(concept_id: str, roles=("TEACHES",), limit: int = 3) -> list[str]:
    out = []
    for link in concept_links(concept_id):
        if link["role"] in roles:
            out += [e for e in link["evidence"] if e not in out and len(e) < 220]
    return sorted(out, key=len)[:limit]


def concept_pack() -> dict:
    """All concepts of the vocabulary as one course pack."""
    topics = []
    for cid, c in concepts().items():
        taught = sorted({l["course"] for l in concept_links(cid) if l["role"] == "TEACHES"})
        topics.append({
            "id": cid, "title": c["label"], "group": c["group"],
            "foundation": foundation_for(cid),
            "prerequisites": [b for b in c.get("builds_on", []) if b in concepts()],
            "objectives": _evidence(cid),
            "taught_in": taught,
        })
    return {"id": CONCEPT_COURSE, "title": "Concept library (all concepts in the catalogue)",
            "level": "master", "description": "Every concept of the course catalogue's knowledge graph. "
            "Prerequisites follow BUILDS_ON links between concepts.", "topics": topics}


def course_pack(code: str) -> dict:
    """One CBS course as a StudyBuddy pack. Topics are shared concept keys."""
    c = catalog_courses()[code]
    roles: dict[str, str] = {}
    evidence: dict[str, list[str]] = defaultdict(list)
    for link in course_links(code):
        cid = link["concept"]
        # a concept the course both requires and teaches counts as taught
        if cid not in roles or ROLE_PRIORITY[link["role"]] > ROLE_PRIORITY[roles[cid]]:
            roles[cid] = link["role"]
        evidence[cid] += [e for e in link["evidence"] if e not in evidence[cid]]
    required = [cid for cid, r in roles.items() if r == "REQUIRES"]
    in_pack = set(roles)
    topics = []
    for cid in sorted(roles, key=lambda k: (ROLE_ORDER[roles[k]], concepts()[k]["label"])):
        con = concepts()[cid]
        pre = [b for b in con.get("builds_on", []) if b in in_pack]
        if roles[cid] != "REQUIRES":
            pre += [r for r in required if r not in pre and r != cid]
        topics.append({
            "id": concept_key(cid), "title": con["label"], "role": roles[cid],
            "foundation": foundation_for(cid),
            "prerequisites": [concept_key(p) for p in pre],
            "objectives": sorted(evidence[cid], key=len)[:3],
        })
    return {
        "id": code, "title": c["title"], "level": "master",
        "description": f"CBS course {code}, {c['ects']} ECTS, {stage_label(c['stage'])}"
                       + (f", {c['track']} track" if c.get("track") else "") + ". "
                       "Topics are the concepts the course expects you to know, teaches and applies "
                       "(from the course catalogue).",
        "url": c.get("url", ""), "literature": c.get("literature", []),
        "learning_objectives": c.get("learning_objectives", []),
        # a course with no matched concept is studied as one topic of its own
        "topics": topics or [{"id": "overview", "title": c["title"], "role": "TEACHES",
                              "prerequisites": [], "objectives": c.get("learning_objectives", [])[:5]}],
    }


def load_pack(course_id: str) -> dict:
    return concept_pack() if course_id == CONCEPT_COURSE else course_pack(course_id)


# ------------------------------------------------------------------ search ---

def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def search(query: str, limit: int = 8) -> dict:
    """Find concepts (by label, alias or id) and courses (by title or code)."""
    q = _norm(query)
    if not q:
        return {"concepts": [], "courses": []}
    scored = []
    for cid, c in concepts().items():
        names = [_norm(c["label"]), _norm(cid)] + [_norm(a) for a in c.get("aliases", [])]
        if q in names:
            score = 3
        elif any(n.startswith(q) or f" {q}" in f" {n}" for n in names):
            score = 2
        elif any(q in n for n in names) or all(w in " ".join(names) for w in q.split()):
            score = 1
        else:
            continue
        scored.append((score, len(concept_links(cid)), cid))
    scored.sort(reverse=True)
    found = []
    for _, _, cid in scored[:limit]:
        uses = defaultdict(list)
        for link in concept_links(cid):
            uses[link["role"]].append(link["course"])
        found.append({"concept": cid, "label": concepts()[cid]["label"], "group": concepts()[cid]["group"],
                      "taught_in": uses.get("TEACHES", []), "applied_in": uses.get("APPLIES", []),
                      "required_by": uses.get("REQUIRES", []),
                      "builds_on": concepts()[cid].get("builds_on", [])})
    courses_found = [{"code": code, "title": c["title"], "stage": stage_label(c["stage"])}
                     for code, c in catalog_courses().items()
                     if q in _norm(c["title"]) or q in _norm(code)][:limit]
    return {"concepts": found, "courses": courses_found}


def is_umbrella(concept_id: str) -> bool:
    """A broad area that other concepts sit under (e.g. statistics, finance)."""
    return any(concept_id in c.get("broader", []) for c in concepts().values())


def downstream(concept_id: str) -> set[str]:
    """Concepts that (transitively) build on this one or are narrower versions of it."""
    children = defaultdict(set)
    for cid, c in concepts().items():
        for parent in c.get("builds_on", []) + c.get("broader", []):
            children[parent].add(cid)
    seen, todo = set(), [concept_id]
    while todo:
        for nxt in children.get(todo.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    seen.discard(concept_id)
    return seen
