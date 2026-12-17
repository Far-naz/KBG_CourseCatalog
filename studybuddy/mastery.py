"""Per-student mastery model: lets each student speed up or slow down.

* Bayesian Knowledge Tracing (BKT) per topic: P(known) is updated after every
  check question the student answers.
* Personal pace: the mastery threshold depends on the student's pace
  ('fast' needs less evidence, 'thorough' more), and can be overridden per
  topic ('skim' / 'deep').
* Spaced review: mastered topics come back after 1, 3, 7, 14, 30... days.
* Prerequisites (also across courses) decide what is unlocked next; gaps in
  foundations are surfaced instead of silently pushing the student forward.
* Concept mastery: catalogue concepts (``concepts.<id>``) are shared by every
  CBS course that uses them, and hand-written topics tagged with a concept
  count towards it too (concept_state).
"""
from __future__ import annotations

from datetime import date, timedelta

from . import catalog, courses, storage

P_LEARN, P_SLIP, P_GUESS = 0.10, 0.10, 0.30
THRESHOLD = {"fast": 0.85, "steady": 0.93, "thorough": 0.97}
TOPIC_PACE_SHIFT = {"skim": -0.10, "normal": 0.0, "deep": +0.02}
PREREQ_OK = 0.70
REVIEW_DAYS = [1, 3, 7, 14, 30, 60]


def _path(student_id: str):
    return storage.student_dir(student_id) / "progress.json"


def load(student_id: str) -> dict:
    return storage.read_json(_path(student_id), {"courses": [], "topics": {}})


def save(student_id: str, progress: dict) -> None:
    storage.write_json(_path(student_id), progress)


def prior(profile: dict, topic: dict) -> float:
    """Starting P(known) from the student's self-rated foundation, if the topic has one."""
    rating = profile["stated"]["foundations"].get(topic.get("foundation", ""), None)
    if rating is None:
        return 0.10
    return round(0.05 + 0.15 * (int(rating) - 1), 2)  # 1 -> 0.05 ... 5 -> 0.65


def enroll(student_id: str, profile: dict, course_id: str) -> dict:
    progress = load(student_id)
    if course_id not in progress["courses"]:
        progress["courses"].append(course_id)
    for t in courses.load_course(course_id)["topics"]:
        key = courses.qualified(course_id, t["id"])
        progress["topics"].setdefault(key, _new_state(prior(profile, t)))
    save(student_id, progress)
    return progress


def _new_state(p: float) -> dict:
    return {"p_known": p, "attempts": 0, "correct": 0, "pace": "normal",
            "mastered_on": None, "review_level": 0, "next_review": None}


def threshold(profile: dict, state: dict) -> float:
    from .profile import effective_pace
    base = THRESHOLD.get(effective_pace(profile), THRESHOLD["steady"])
    return min(0.99, base + TOPIC_PACE_SHIFT.get(state.get("pace", "normal"), 0.0))


def bkt_update(p: float, correct: bool) -> float:
    if correct:
        post = p * (1 - P_SLIP) / (p * (1 - P_SLIP) + (1 - p) * P_GUESS)
    else:
        post = p * P_SLIP / (p * P_SLIP + (1 - p) * (1 - P_GUESS))
    return post + (1 - post) * P_LEARN


def record_check(student_id: str, profile: dict, topic_key: str, correct: bool, today: date | None = None) -> dict:
    """Update mastery after one check question. Returns the new topic state."""
    today = today or date.today()
    progress = load(student_id)
    state = progress["topics"].setdefault(topic_key, _new_state(0.1))
    was_mastered = state["mastered_on"] is not None
    state["p_known"] = round(bkt_update(state["p_known"], correct), 4)
    state["attempts"] += 1
    state["correct"] += int(correct)

    if was_mastered:  # this was a spaced review
        if correct:
            state["review_level"] = min(state["review_level"] + 1, len(REVIEW_DAYS) - 1)
        else:
            state["review_level"] = 0
            state["p_known"] = min(state["p_known"], threshold(profile, state) - 0.05)
            state["mastered_on"] = None
    if state["mastered_on"] is None and state["p_known"] >= threshold(profile, state):
        state["mastered_on"] = today.isoformat()
    if state["mastered_on"]:
        state["next_review"] = (today + timedelta(days=REVIEW_DAYS[state["review_level"]])).isoformat()
    else:
        state["next_review"] = None
    save(student_id, progress)
    return state


def set_pace(student_id: str, topic_key: str, pace: str) -> dict:
    if pace not in TOPIC_PACE_SHIFT:
        raise ValueError(f"pace must be one of {list(TOPIC_PACE_SHIFT)}")
    progress = load(student_id)
    progress["topics"].setdefault(topic_key, _new_state(0.1))["pace"] = pace
    save(student_id, progress)
    return progress["topics"][topic_key]


def concept_state(progress: dict, profile: dict, concept_id: str,
                  tags: dict[str, list[str]] | None = None) -> dict:
    """What we know about one catalogue concept, from every topic that covers it.

    Combines the shared concept topic and hand-written topics tagged with the
    concept, weighted by how many checks each has. Status:
      mastered  reached the student's mastery target
      solid     good enough to build on (>= PREREQ_OK)
      weak      tested, but below PREREQ_OK
      untested  no checks yet: the value is only the starting guess
    """
    tags = courses.concept_tags() if tags is None else tags
    keys = [catalog.concept_key(concept_id), *tags.get(concept_id, [])]
    states = {k: progress["topics"][k] for k in keys
              if k in progress["topics"] and progress["topics"][k]["attempts"] > 0}
    attempts = sum(s["attempts"] for s in states.values())
    if attempts:
        p = sum(s["p_known"] * s["attempts"] for s in states.values()) / attempts
    else:
        p = prior(profile, {"foundation": catalog.foundation_for(concept_id) or ""})
    target = threshold(profile, {"pace": "normal"})
    if attempts and (p >= target or all(s["mastered_on"] for s in states.values())):
        status = "mastered"
    elif attempts and p >= PREREQ_OK:
        status = "solid"
    elif attempts:
        status = "weak"
    else:
        status = "untested"
    return {"concept": concept_id, "p_known": round(p, 2), "attempts": attempts,
            "correct": sum(s["correct"] for s in states.values()), "status": status,
            "target": target, "from_topics": sorted(states)}


def _p(progress: dict, profile: dict, key: str) -> float:
    cid = catalog.concept_of(key)
    if cid and catalog.available():  # count evidence from every topic that covers this concept
        rolled = concept_state(progress, profile, cid)
        if rolled["attempts"]:
            return max(rolled["p_known"], progress["topics"].get(key, {}).get("p_known", 0.0))
    if key in progress["topics"]:
        return progress["topics"][key]["p_known"]
    try:  # cross-course prerequisite the student is not enrolled in
        cid, tid = key.split(".", 1)
        return prior(profile, courses.get_topic(cid, tid))
    except (courses.CourseError, ValueError):
        return 0.0


def plan(student_id: str, profile: dict, course_id: str, today: date | None = None) -> dict:
    """What should this student do next in this course?"""
    today = today or date.today()
    progress = load(student_id)
    tags = courses.concept_tags() if catalog.available() else {}
    out = {"reviews_due": [], "in_progress": [], "ready": [], "blocked": [], "mastered": []}
    for t in courses.load_course(course_id)["topics"]:
        key = courses.qualified(course_id, t["id"])
        st = progress["topics"].get(key) or _new_state(prior(profile, t))
        cid = catalog.concept_of(key)
        if cid and not st["attempts"] and tags.get(cid):  # learned through a tagged hand-written topic
            rolled = concept_state(progress, profile, cid, tags)
            if rolled["attempts"]:
                st = {**st, "p_known": rolled["p_known"], "attempts": rolled["attempts"],
                      "mastered_on": today.isoformat() if rolled["status"] == "mastered" else None}
        item = {"topic": key, "title": t["title"], "p_known": round(st["p_known"], 2),
                "target": threshold(profile, st), "pace": st.get("pace", "normal")}
        if st["mastered_on"]:
            if st["next_review"] and st["next_review"] <= today.isoformat():
                out["reviews_due"].append(item)
            else:
                out["mastered"].append(item)
            continue
        gaps = [courses.qualified(course_id, p) for p in t.get("prerequisites", [])]
        gaps = [g for g in gaps if _p(progress, profile, g) < PREREQ_OK]
        if gaps:
            out["blocked"].append({**item, "missing_prerequisites": gaps})
        elif st["attempts"] > 0:
            out["in_progress"].append(item)
        else:
            out["ready"].append(item)
    out["next"] = (out["reviews_due"] or out["in_progress"] or out["ready"] or [None])[0]
    if out["next"] is None and out["blocked"]:
        out["next"] = {"topic": out["blocked"][0]["missing_prerequisites"][0], "reason": "prerequisite gap"}
    return out
