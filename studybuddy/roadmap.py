"""The student's study road map: the programme's courses joined with their own mastery.

Answers four questions for one student:

  roadmap()           Where am I in my programme? Every course, by semester, with
                      how ready I am for it (the concepts it expects me to know)
                      and how far I am with what it teaches.
  weak_spots()        Which concepts do I most need help with? Ranked by how much I
                      still need to learn x how much of my programme depends on it,
                      with the reasons spelled out.
  improvement_plan()  How do I get better at one concept? Steps in the formats that
                      work for me, the courses and literature that teach it, the
                      foundations to fix first, and when and how long to study.
  diagnostic()        Which concepts should a short test check first, when we don't
                      know yet? (The buddy asks one question per concept.)

format_experiment() picks a format to try next, so the buddy finds out what works
for the student instead of only confirming the questionnaire.
"""
from __future__ import annotations

import math
from collections import Counter

from . import catalog, courses, mastery, profile as prof, storage

ROLE_WEIGHT = {"REQUIRES": 1.5, "APPLIES": 1.2, "TEACHES": 1.0}
STATUS_ORDER = {"weak": 0, "untested": 1, "solid": 2, "mastered": 3}

# How to work on a concept in each format. {label} = concept, {foundations} = what it builds on.
FORMAT_ACTIONS = {
    "listening": [
        "Ask your buddy for a 10-minute podcast-style episode on {label}: two voices, plain words, "
        "no formulas read aloud. Listen on a walk or commute, then explain it back out loud.",
        "Talk it through: explain {label} aloud to a friend or study group, or to your buddy.",
    ],
    "visual": [
        "Ask your buddy for a diagram of {label} and sketch it yourself from memory afterwards.",
        "Draw a concept map that links {label} to {foundations} and to the courses that use it.",
    ],
    "reading": [
        "Read the relevant chapter (see the literature below) and turn it into one page of structured notes.",
        "Ask your buddy for crisp notes on {label}: definition, key result, one worked example.",
    ],
    "writing": [
        "Write a half-page summary of {label} in your own words and ask your buddy to check it.",
        "Make 5-8 flashcards on {label} (definitions, assumptions, typical mistakes) and review them on the schedule below.",
    ],
    "practice": [
        "Work three problems on {label}, each a bit harder than the last; ask your buddy for them and for feedback.",
        "Reproduce a small example on data or in code (R/Stata/Python) and explain every number in the output.",
    ],
}
ALWAYS = [
    "Start every session with 2-3 questions from memory before looking anything up (retrieval practice).",
    "Come back to it after 1, 3 and 7 days; your buddy schedules these reviews once you pass its checks.",
]


def _confusion_by_concept(student_id: str) -> Counter:
    tags = courses.concept_tags()
    by_topic = {k: c for c, keys in tags.items() for k in keys}
    out = Counter()
    for e in storage.read_jsonl(storage.student_dir(student_id) / "sessions.jsonl"):
        if e.get("type") == "signal" and e.get("kind") == "confusion" and e.get("weight", 1) > 0:
            topic = e.get("topic") or ""
            cid = catalog.concept_of(topic) or by_topic.get(topic)
            if cid:
                out[cid] += 1
    return out


def _states(student_id: str, profile: dict) -> dict[str, dict]:
    progress, tags = mastery.load(student_id), courses.concept_tags()
    return {cid: mastery.concept_state(progress, profile, cid, tags) for cid in catalog.concepts()}


def _track(profile: dict, track: str | None) -> str:
    return profile.get("track", "") if track is None else track


def programme_courses(track: str = "") -> list[dict]:
    """Catalogue courses on this track, in the order a student meets them."""
    order = {s: i for i, s in enumerate(catalog.STAGE_ORDER)}
    cs = [c for c in catalog.catalog_courses().values() if catalog.in_track(c, track)]
    return sorted(cs, key=lambda c: (order.get(c["stage"], 99), c["code"]))


# ----------------------------------------------------------------- road map ---

def roadmap(student_id: str, profile: dict, track: str | None = None) -> dict:
    """Every course on the student's track, by stage, with readiness and progress."""
    track = _track(profile, track)
    states = _states(student_id, profile)
    enrolled = set(mastery.load(student_id)["courses"])
    stages: dict[int, list] = {}
    for c in programme_courses(track):
        by_role: dict[str, list] = {"REQUIRES": [], "TEACHES": [], "APPLIES": []}
        for link in catalog.course_links(c["code"]):
            if link["concept"] not in {x["concept"] for x in by_role[link["role"]]}:
                by_role[link["role"]].append(states[link["concept"]])

        def mean(xs):
            return round(sum(x["p_known"] for x in xs) / len(xs), 2) if xs else None
        learn = by_role["TEACHES"] + by_role["APPLIES"]
        known = [x for x in learn if x["status"] in ("solid", "mastered")]
        stages.setdefault(c["stage"], []).append({
            "code": c["code"], "title": c["title"], "ects": c["ects"], "track": c.get("track"),
            "url": c.get("url"), "enrolled": c["code"] in enrolled,
            # readiness: estimated mastery of what the course expects you to know
            "readiness": mean(by_role["REQUIRES"]),
            "untested_required": sum(1 for x in by_role["REQUIRES"] if x["status"] == "untested"),
            # progress: share of what it teaches/applies that you have shown you know
            "progress": round(len(known) / len(learn), 2) if learn else None,
            "tested": sum(1 for x in learn if x["attempts"]),
            "mastered": sum(1 for x in learn if x["status"] == "mastered"),
            "to_learn": len(learn),
            "gaps": [x["concept"] for x in by_role["REQUIRES"] if x["status"] in ("weak", "untested")],
            "weak": sorted({x["concept"] for x in by_role["REQUIRES"] + learn if x["status"] == "weak"}),
            "concepts": {role: [{"concept": x["concept"], "label": catalog.concepts()[x["concept"]]["label"],
                                 "p_known": x["p_known"], "status": x["status"]} for x in xs]
                         for role, xs in by_role.items()},
        })
    return {
        "track": prof.TRACKS.get(track, "both tracks"),
        "stages": [{"stage": s, "label": catalog.stage_label(s), "courses": stages[s]}
                   for s in catalog.STAGE_ORDER if s in stages],
        "totals": dict(Counter(st["status"] for cid, st in states.items() if catalog.concept_links(cid))),
    }


def roadmap_text(rm: dict) -> str:
    """Compact text version for the buddy."""
    lines = [f"Road map ({rm['track']}). Concepts: {rm['totals']}."]
    for st in rm["stages"]:
        lines.append(f"\n## {st['label']}")
        for c in st["courses"]:
            ready = "no prior knowledge listed" if c["readiness"] is None else \
                f"ready {c['readiness']:.0%}" + (f" ({c['untested_required']} untested)"
                                                 if c["untested_required"] else "")
            mark = " [enrolled]" if c["enrolled"] else ""
            weak = f"; weak: {', '.join(c['weak'])}" if c["weak"] else ""
            lines.append(f"- {c['code']} {c['title']}{mark}: {ready}; {c['mastered']}/{c['to_learn']} "
                         f"concepts mastered, {c['tested']} tested{weak}")
    return "\n".join(lines)


# --------------------------------------------------------------- weak spots ---

def _importance(cid: str, on_track: set[str], enrolled: set[str]) -> float:
    """How much of the student's programme depends on a concept."""
    uses = [l for l in catalog.concept_links(cid) if l["course"] in on_track]
    if not uses:
        return 0.0
    imp = sum(ROLE_WEIGHT[l["role"]] * (2 if l["course"] in enrolled else 1) for l in uses)
    imp += 0.3 * min(len(catalog.downstream(cid)), 10)
    if catalog.is_umbrella(cid):  # broad areas ("Statistics") are better worked on through their parts
        imp *= 0.5
    return imp


STATUS_FACTOR = {"weak": 1.0, "untested": 0.35, "solid": 0.6}


def weak_spots(student_id: str, profile: dict, track: str | None = None, course: str | None = None,
               limit: int = 8, include_untested: bool = True) -> list[dict]:
    """Concepts the student most needs help with, best first, with the reasons.

    score = (1 - mastery) x importance x status factor x (1 + 0.3 x times stuck)
    importance counts the courses on the student's track that use the concept
    (expecting it as prior knowledge counts most, courses they are enrolled in
    double) and the concepts that build on it. Proven gaps (weak) rank above
    concepts we know nothing about yet (untested). With `course`, only that
    course's concepts count.
    """
    track = _track(profile, track)
    states = _states(student_id, profile)
    enrolled = set(mastery.load(student_id)["courses"])
    stuck = _confusion_by_concept(student_id)
    on_track = {c["code"] for c in programme_courses(track)}
    scope = None
    if course in catalog.catalog_courses():
        scope = {l["concept"] for l in catalog.course_links(course)}
        on_track.add(course)
    elif course:  # hand-written course: the catalogue concepts its topics are tagged with
        scope = {cid for t in courses.load_course(course)["topics"] for cid in t.get("concepts", [])}

    out = []
    for cid, st in states.items():
        if scope is not None and cid not in scope:
            continue
        if st["status"] == "mastered" or (st["status"] == "untested" and not include_untested):
            continue
        importance = _importance(cid, on_track, enrolled)
        if not importance:
            continue
        score = (1 - st["p_known"]) * importance * STATUS_FACTOR[st["status"]] * (1 + 0.3 * stuck[cid])
        uses = [l for l in catalog.concept_links(cid) if l["course"] in on_track]
        reasons = []
        if st["attempts"]:
            reasons.append(f"{st['correct']} of {st['attempts']} check answers right (mastery {st['p_known']:.0%})")
        else:
            reasons.append("not tested yet: a short diagnostic will tell")
        if stuck[cid]:
            reasons.append(f"you got stuck on it {stuck[cid]}x")
        req = sorted({l["course"] for l in uses if l["role"] == "REQUIRES"})
        if req:
            reasons.append("expected as prior knowledge in " + ", ".join(_course_name(c) for c in req[:3])
                           + (f" and {len(req) - 3} more" if len(req) > 3 else ""))
        used = sorted({l["course"] for l in uses if l["role"] != "REQUIRES"})
        if used:
            reasons.append(f"taught or used in {len(used)} course(s) on your track")
        later = len(catalog.downstream(cid))
        if later:
            reasons.append(f"{later} other concept{'s build' if later > 1 else ' builds'} on it")
        out.append({"concept": cid, "label": catalog.concepts()[cid]["label"], "status": st["status"],
                    "p_known": st["p_known"], "attempts": st["attempts"], "score": round(score, 2),
                    "reasons": reasons})
    out.sort(key=lambda x: (STATUS_ORDER[x["status"]], -x["score"]))  # weak, then untested, then solid
    return out[:limit]


def _course_name(code: str) -> str:
    c = catalog.catalog_courses().get(code)
    return f"{c['title']} ({code})" if c else code


# --------------------------------------------------------- improvement plan ---

def improvement_plan(student_id: str, profile: dict, concept_id: str) -> dict:
    """How this student can get better at one concept: what, in which format, where and when."""
    if concept_id not in catalog.concepts():
        hits = catalog.search(concept_id, limit=1)["concepts"]
        if not hits:
            raise ValueError(f"Unknown concept '{concept_id}'. Try search_catalog first.")
        concept_id = hits[0]["concept"]
    con = catalog.concepts()[concept_id]
    progress, tags = mastery.load(student_id), courses.concept_tags()
    st = mastery.concept_state(progress, profile, concept_id, tags)

    # foundations first: concepts it builds on that are not yet solid
    foundations = []
    for b in con.get("builds_on", []):
        bs = mastery.concept_state(progress, profile, b, tags)
        if bs["status"] in ("weak", "untested"):
            foundations.append({"concept": b, "label": catalog.concepts()[b]["label"],
                                "status": bs["status"], "p_known": bs["p_known"]})
    fnames = ", ".join(catalog.concepts()[b]["label"] for b in con.get("builds_on", [])) or "what you already know"

    # resources: hand-written topics covering it, and the courses that teach it
    resources: dict[str, list[str]] = {}
    for key in tags.get(concept_id, []):
        topic = courses.get_topic(key.split(".")[0], key)
        for fmt, items in (topic.get("resources") or {}).items():
            resources.setdefault(fmt, []).extend(i for i in items if i not in resources.get(fmt, []))
    taught = []
    for link in catalog.concept_links(concept_id):
        if link["role"] in ("TEACHES", "APPLIES"):
            c = catalog.catalog_courses()[link["course"]]
            taught.append({"code": c["code"], "title": c["title"], "role": link["role"],
                           "stage": catalog.stage_label(c["stage"]), "url": c.get("url"),
                           "why": min(link["evidence"], key=len) if link["evidence"] else ""})
            for lit in c.get("literature", []):
                if len(lit) > 25 and lit not in resources.get("reading", []):
                    resources.setdefault("reading", []).append(lit)
    taught.sort(key=lambda t: (t["role"] != "TEACHES", t["code"]))

    ranked = prof.effective_modalities(profile)
    steps = []
    for fmt in ranked[:3]:
        for action in FORMAT_ACTIONS[fmt][:2 if fmt == ranked[0] else 1]:
            steps.append({"format": fmt, "do": action.format(label=con["label"], foundations=fnames)})
    if "practice" not in ranked[:3]:  # everyone needs to test themselves
        steps.append({"format": "practice", "do": FORMAT_ACTIONS["practice"][0].format(label=con["label"],
                                                                                    foundations=fnames)})

    times = prof.best_study_times(profile)
    minutes = int(profile["stated"].get("session_minutes", 25))
    gap = max(0.0, st["target"] - st["p_known"])
    sessions = 1 if st["status"] == "untested" else max(1, math.ceil(gap / 0.15))
    return {
        "concept": concept_id, "label": con["label"], "status": st["status"], "p_known": st["p_known"],
        "target": st["target"], "fix_first": foundations,
        "steps": steps, "always": ALWAYS,
        "formats_used": ranked[:3],
        "where_taught": taught[:6],
        "resources": {k: v[:4] for k, v in resources.items()},
        "when": {"slots": times["slots"], "because": times["source"], "session_minutes": minutes,
                 "sessions": sessions,
                 "advice": f"{sessions} session(s) of ~{minutes} min in the {' or '.join(times['slots'])}, "
                           "spread over different days rather than in one go."
                           if st["status"] != "untested" else
                           f"Start with one ~{min(minutes, 15)}-minute diagnostic with your buddy."},
    }


def improvement_text(plan: dict) -> str:
    lines = [f"# {plan['label']}: {plan['status']} (mastery {plan['p_known']:.0%}, target {plan['target']:.0%})"]
    if plan["fix_first"]:
        lines.append("Fix first: " + ", ".join(f"{f['label']} ({f['status']})" for f in plan["fix_first"]))
    lines.append(f"Steps (in your formats: {', '.join(plan['formats_used'])}):")
    lines += [f"- [{s['format']}] {s['do']}" for s in plan["steps"]]
    lines += [f"- {a}" for a in plan["always"]]
    lines.append(f"When: {plan['when']['advice']} (from {plan['when']['because']})")
    if plan["where_taught"]:
        lines.append("Taught in: " + "; ".join(f"{t['title']} ({t['code']}, {t['stage']})"
                                              for t in plan["where_taught"]))
    for fmt, items in plan["resources"].items():
        lines.append(f"{fmt.capitalize()}: " + "; ".join(items))
    return "\n".join(lines)


# --------------------------------------------------------------- diagnostic ---

def diagnostic(student_id: str, profile: dict, course: str | None = None, n: int = 5) -> list[dict]:
    """Untested (or barely tested) concepts to check first, with what to ask about.

    For a course: the concepts it expects you to know come first. Without a
    course: the concepts the most of the student's programme depends on.
    """
    states = _states(student_id, profile)
    if course in catalog.catalog_courses():
        on_track = {c["code"] for c in programme_courses(_track(profile, None))} | {course}
        enrolled = set(mastery.load(student_id)["courses"])
        topics = [t for t in courses.load_course(course)["topics"] if catalog.concept_of(t["id"])]
        topics.sort(key=lambda t: (t.get("role") != "REQUIRES",
                                   -_importance(catalog.concept_of(t["id"]), on_track, enrolled)))
        order = [catalog.concept_of(t["id"]) for t in topics]
    else:
        order = [w["concept"] for w in weak_spots(student_id, profile, course=course, limit=50)]
    out = []
    for cid in order:
        st = states[cid]
        if st["attempts"] >= 2 or st["status"] == "mastered":
            continue
        ask = catalog._evidence(cid, roles=("TEACHES", "APPLIES", "REQUIRES"), limit=2)
        out.append({"topic": catalog.concept_key(cid), "label": catalog.concepts()[cid]["label"],
                    "status": st["status"], "ask_about": ask,
                    "how": "Ask ONE short question at the level of these course sentences, then record_check "
                           f"with topic '{catalog.concept_key(cid)}'."})
        if len(out) >= n:
            break
    return out


# ------------------------------------------------------- format experiment ---

def format_experiment(profile: dict) -> dict:
    """Which format to try next. Mostly use the best one; sometimes test another
    with little evidence so the learner model can find out if it works better."""
    learned = profile.get("learned", {}).get("formats", {})
    evidence = learned.get("evidence", {})
    ranked = prof.effective_modalities(profile)
    candidates = ranked[1:]  # the best format gets used anyway
    pick = min(candidates, key=lambda m: (evidence.get(m, 0), ranked.index(m)))
    return {
        "best_format": ranked[0], "try": pick, "evidence_so_far": evidence.get(pick, 0),
        "how": f"Explain the next idea once in '{pick}' style (instead of '{ranked[0]}'), then ask one check "
               f"question and record_check with modality='{pick}'. Ask which version helped more and record "
               "it with rate_explanation / note_learning_signal.",
    }
