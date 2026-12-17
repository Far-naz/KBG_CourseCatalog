"""Course packs: each course is a folder `courses/<course_id>/course.yaml`.

Students (or teachers) add a course by copying `courses/_template` and filling
in topics. Prerequisites can point to topics in other courses with
`other_course.topic_id`, so e.g. econometrics can build on linear algebra.

Every course of the CBS course catalogue is also available as a generated pack
(see catalog.py): its id is the CBS course code, e.g. ``KAN-CEADO1004U``, and
``concepts`` is the whole concept library. A hand-written topic can name the
catalogue concepts it covers with ``concepts: [linear_regression]`` so its
progress shows on the student's programme road map.
"""
from __future__ import annotations

import shutil
from functools import lru_cache

import yaml

from . import catalog, storage

REQUIRED_TOPIC_KEYS = {"id", "title"}


class CourseError(ValueError):
    pass


def list_courses() -> list[str]:
    if not storage.COURSES_DIR.exists():
        return []
    return sorted(
        p.name for p in storage.COURSES_DIR.iterdir()
        if (p / "course.yaml").exists() and not p.name.startswith("_")
    )


@lru_cache(maxsize=None)
def _load_cached(course_id: str, mtime: float) -> dict:
    path = storage.COURSES_DIR / course_id / "course.yaml"
    course = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    validate(course, course_id)
    return course


@lru_cache(maxsize=None)
def _catalog_cached(course_id: str, mtime: float) -> dict:
    course = catalog.load_pack(course_id)
    validate(course, course_id)
    return course


def all_courses() -> list[str]:
    """Hand-written packs first, then the concept library and the catalogue's courses."""
    extra = [catalog.CONCEPT_COURSE, *catalog.catalog_courses()] if catalog.available() else []
    return list_courses() + extra


def course_title(course_id: str) -> str:
    """Label for menus, e.g. 'KAN-CEADO1004U · Econometrics'."""
    try:
        title = load_course(course_id)["title"]
    except CourseError:
        return course_id
    return f"{course_id} · {title}" if course_id in catalog.catalog_courses() else title


def load_course(course_id: str) -> dict:
    path = storage.COURSES_DIR / course_id / "course.yaml"
    if path.exists():
        return _load_cached(course_id, path.stat().st_mtime)
    if catalog.available() and catalog.is_catalog_course(course_id):
        return _catalog_cached(course_id, catalog.CATALOG_FILE.stat().st_mtime)
    raise CourseError(f"Unknown course '{course_id}'. Hand-written: {', '.join(list_courses())}; "
                      "or any CBS course code from the catalogue (see search_catalog).")


def validate(course: dict, course_id: str) -> None:
    if course.get("id") != course_id:
        raise CourseError(f"{course_id}/course.yaml: 'id' must be '{course_id}'")
    topics = course.get("topics") or []
    if not topics:
        raise CourseError(f"{course_id}: course has no topics")
    ids = set()
    for t in topics:
        missing = REQUIRED_TOPIC_KEYS - set(t)
        if missing:
            raise CourseError(f"{course_id}: topic {t} is missing {missing}")
        if t["id"] in ids:
            raise CourseError(f"{course_id}: duplicate topic id '{t['id']}'")
        ids.add(t["id"])
    for t in topics:
        for pre in t.get("prerequisites", []):
            if "." not in pre and pre not in ids:
                raise CourseError(f"{course_id}: topic '{t['id']}' has unknown prerequisite '{pre}'")
        known = catalog.concepts()
        for cid in t.get("concepts", []):
            if known and cid not in known:
                raise CourseError(f"{course_id}: topic '{t['id']}' names unknown catalogue concept '{cid}' "
                                  "(see graph/concepts.yaml)")


def concept_tags() -> dict[str, list[str]]:
    """Catalogue concept -> hand-written topic keys that cover it (from `concepts:` tags)."""
    out: dict[str, list[str]] = {}
    for cid in list_courses():
        for t in load_course(cid)["topics"]:
            for concept in t.get("concepts", []):
                out.setdefault(concept, []).append(qualified(cid, t["id"]))
    return out


def qualified(course_id: str, topic_id: str) -> str:
    return topic_id if "." in topic_id else f"{course_id}.{topic_id}"


def get_topic(course_id: str, topic_id: str) -> dict:
    if "." in topic_id:
        course_id, topic_id = topic_id.split(".", 1)
    for t in load_course(course_id)["topics"]:
        if t["id"] == topic_id:
            return t
    raise CourseError(f"Unknown topic '{topic_id}' in course '{course_id}'")


def create_course(course_id: str, title: str, description: str = "") -> str:
    """Copy the template into a new course folder and return its id."""
    cid = storage.slug(course_id)
    dest = storage.COURSES_DIR / cid
    if dest.exists() or catalog.is_catalog_course(cid):
        raise CourseError(f"Course '{cid}' already exists")
    shutil.copytree(storage.COURSES_DIR / "_template", dest)
    path = dest / "course.yaml"
    text = path.read_text(encoding="utf-8")
    text = text.replace("id: my_course", f"id: {cid}").replace("title: My Course", f"title: {title}")
    if description:
        text = text.replace("  One or two sentences about what the course covers.", "  " + " ".join(description.split()))
    path.write_text(text, encoding="utf-8")
    load_course(cid)
    return cid


def course_map(course_id: str) -> str:
    """Compact text outline of a course for the buddy's context."""
    c = load_course(course_id)
    lines = [f"# {c['title']} ({c['id']}) - {c.get('level', '')}", c.get("description", "").strip(), ""]
    if c.get("learning_objectives"):
        lines += ["Official learning objectives:"] + [f"  * {o}" for o in c["learning_objectives"]] + [""]
    if c.get("literature"):
        lines += ["Literature: " + "; ".join(c["literature"]), ""]
    for t in c["topics"]:
        pre = ", ".join(t.get("prerequisites", [])) or "none"
        role = f"{catalog.ROLE_WORDS[t['role']]}: " if t.get("role") in catalog.ROLE_WORDS else ""
        lines.append(f"- [{t['id']}] {role}{t['title']} (prereqs: {pre}; ~{t.get('minutes', 60)} min)")
        for o in t.get("objectives", []):
            lines.append(f"    * {o}")
    return "\n".join(lines)
