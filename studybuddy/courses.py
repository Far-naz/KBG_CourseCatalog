"""Course packs: each course is a folder `courses/<course_id>/course.yaml`.

Students (or teachers) add a course by copying `courses/_template` and filling
in topics. Prerequisites can point to topics in other courses with
`other_course.topic_id`, so e.g. econometrics can build on linear algebra.
"""
from __future__ import annotations

import shutil
from functools import lru_cache

import yaml

from . import storage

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


def load_course(course_id: str) -> dict:
    path = storage.COURSES_DIR / course_id / "course.yaml"
    if not path.exists():
        raise CourseError(f"Unknown course '{course_id}'. Available: {', '.join(list_courses())}")
    return _load_cached(course_id, path.stat().st_mtime)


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
    if dest.exists():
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
    for t in c["topics"]:
        pre = ", ".join(t.get("prerequisites", [])) or "none"
        lines.append(f"- [{t['id']}] {t['title']} (prereqs: {pre}; ~{t.get('minutes', 60)} min)")
        for o in t.get("objectives", []):
            lines.append(f"    * {o}")
    return "\n".join(lines)
