"""Step 1 of the system: the student learns about their own learning behaviour.

Two sources feed the profile:
  * stated   - a short onboarding questionnaire (what the student *thinks* works)
  * observed - the activity log (what *actually* works: time of day, format, pace)

Note on "learning styles": research finds little evidence that matching teaching
to a self-reported style (visual/auditory/...) improves results on its own.
So we treat formats as *preferences* - good for motivation - and let the
observed data decide what actually works for this student, while the buddy
always uses well-supported techniques (retrieval practice, spacing,
worked examples, self-explanation).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone

from . import storage

MODALITIES = {
    "visual": "diagrams, graphs, videos, geometric intuition",
    "listening": "podcasts, recorded lectures, talking it through",
    "reading": "textbooks, lecture notes, reading proofs",
    "writing": "summarising in own words, deriving on paper, flashcards",
    "practice": "solving problems, coding, simulations",
}

TIME_SLOTS = {
    "early_morning": (5, 9),
    "morning": (9, 12),
    "afternoon": (12, 17),
    "evening": (17, 21),
    "night": (21, 29),  # 21:00-05:00
}

# Each question: options map to score increments.
QUESTIONS = [
    {
        "id": "new_concept",
        "text": "When you meet a brand-new concept (e.g. eigenvalues), what helps you most first?",
        "options": {
            "A picture or graph of what is going on": {"visual": 2},
            "Someone explaining it out loud (lecture, podcast, friend)": {"listening": 2},
            "A clear written explanation I can read at my own pace": {"reading": 2},
            "Trying a small example myself straight away": {"practice": 2},
        },
    },
    {
        "id": "remember",
        "text": "Which of these makes things stick for you?",
        "options": {
            "Drawing mind-maps or sketches": {"visual": 1, "writing": 1},
            "Re-listening or explaining it aloud to someone": {"listening": 2},
            "Writing summaries / flashcards in my own words": {"writing": 2},
            "Doing many exercises": {"practice": 2},
        },
    },
    {
        "id": "commute",
        "text": "You have 30 minutes on a bus. What would you realistically do?",
        "options": {
            "Listen to a podcast or recorded lecture": {"listening": 2},
            "Read notes or a chapter on my phone": {"reading": 2},
            "Watch a short explainer video": {"visual": 2},
            "Nothing study-related - I need focused desk time": {"practice": 1, "writing": 1},
        },
    },
    {
        "id": "stuck",
        "text": "When you are stuck on a derivation, you usually...",
        "options": {
            "Draw it": {"visual": 2},
            "Talk it through with someone": {"listening": 2},
            "Re-read the textbook section": {"reading": 2},
            "Write it out again line by line": {"writing": 2},
        },
    },
]

ENERGY_QUESTION = {
    "id": "best_time",
    "text": "When do you usually feel most focused? (pick one or more)",
    "options": list(TIME_SLOTS),
}

PACE_QUESTION = {
    "id": "pace",
    "text": "How do you like to move through material?",
    "options": {
        "fast": "Skim what I know, go deep only where needed",
        "steady": "Steady pace, one topic at a time",
        "thorough": "Slow and thorough - I want every step justified",
    },
}

SESSION_QUESTION = {
    "id": "session_minutes",
    "text": "How long can you usually concentrate in one sitting?",
    "options": {"15": "~15 min", "25": "~25 min (Pomodoro)", "45": "~45 min", "90": "60-90 min"},
}

FOUNDATIONS = ["linear_algebra", "calculus", "probability_statistics", "optimization", "programming"]

# A quick, optional self-test for "morning or evening learner?". Negative points
# lean morning, positive lean evening. It is a rough first guess, not a validated
# instrument: the accuracy of checks by time of day (observed_behaviour) takes over.
CHRONOTYPE_QUESTIONS = [
    {"id": "free_wake", "text": "On a free day with no alarm, when would you naturally wake up?",
     "options": {"Before 7:00": -2, "7:00-8:30": -1, "8:30-10:00": 1, "After 10:00": 2}},
    {"id": "hard_task", "text": "You have a free day and a hard problem set. When do you tackle the hardest part?",
     "options": {"Early morning": -2, "Late morning": -1, "Afternoon": 1, "Evening or night": 2}},
    {"id": "sleepy", "text": "When do you usually start to feel sleepy in the evening?",
     "options": {"Before 22:00": -2, "22:00-23:30": -1, "23:30-01:00": 1, "After 01:00": 2}},
    {"id": "first_hour", "text": "How alert are you in the first hour after you get up?",
     "options": {"Wide awake": -2, "Fairly alert": -1, "A bit slow": 1, "Foggy for a long while": 2}},
]
CHRONOTYPES = {
    "morning": ["early_morning", "morning"],
    "intermediate": ["morning", "afternoon"],
    "evening": ["afternoon", "evening"],
}
TRACKS = {"advanced": "Advanced Economics and Finance", "applied": "Applied Economics and Finance"}

# How the student wants the buddy's answers to look. Asked in "Know yourself";
# written into the student's SKILL.md (skillfile.py), which the buddy follows.
OUTPUT_OPTIONS = {
    "length": {"text": "How long should explanations be?",
               "options": {"short": "Short: the key idea in a few lines, more if I ask",
                           "medium": "Medium: the idea, one example, one check",
                           "detailed": "Detailed: every step justified"}},
    "maths": {"text": "How should maths be written?",
              "options": {"latex": "Formulas (LaTeX), step by step",
                          "words_first": "In words first, then the formula",
                          "minimal": "As little maths as possible, intuition and numbers"}},
    "examples": {"text": "Examples from...",
                 "options": {"finance": "Finance and markets", "business": "Firms and business cases",
                             "everyday": "Everyday life", "data": "Real data and code (R/Stata/Python)"}},
    "tone": {"text": "Tone",
             "options": {"friendly": "Friendly and encouraging", "direct": "Direct and to the point",
                         "academic": "Academic, like a good textbook"}},
}
EXTRAS = {
    "check_question": "End with one quick check question",
    "summary": "End with a 3-line summary",
    "podcast": "Offer podcast-style episodes (two voices) for revision",
    "flashcards": "Offer flashcards for what we covered",
    "diagram": "Start with a picture or diagram when possible",
    "exam_tips": "Point out typical exam mistakes",
}
LANGUAGES = ["English", "Danish", "German", "Swedish", "Norwegian", "Spanish", "French", "Italian",
             "Chinese", "Persian", "Arabic", "Turkish", "Hindi"]
DEFAULT_OUTPUT = {"length": "medium", "maths": "words_first", "examples": "finance", "tone": "friendly",
                  "extras": ["check_question"], "terms_in_english": True}


def output_prefs(profile: dict) -> dict:
    return {**DEFAULT_OUTPUT, **profile.get("output", {})}


def set_output(student_id: str, language: str | None = None, **prefs) -> dict:
    """Save answer-style preferences (keys of OUTPUT_OPTIONS, `extras`, `terms_in_english`)."""
    profile = load_profile(student_id)
    out = output_prefs(profile)
    for k, v in prefs.items():
        if k in OUTPUT_OPTIONS and v not in OUTPUT_OPTIONS[k]["options"]:
            raise ValueError(f"{k} must be one of {list(OUTPUT_OPTIONS[k]['options'])}")
        if k == "extras" and any(e not in EXTRAS for e in v):
            raise ValueError(f"extras must be from {list(EXTRAS)}")
        if k not in OUTPUT_OPTIONS and k not in ("extras", "terms_in_english"):
            raise ValueError(f"unknown preference '{k}'")
        out[k] = v
    profile["output"] = out
    if language:
        profile["language"] = language
    save_profile(profile)
    return profile


def score_answers(answers: dict[str, str]) -> dict[str, float]:
    """Turn questionnaire answers into normalised modality weights (sum to 1)."""
    scores = {m: 1.0 for m in MODALITIES}  # small prior so nothing is zero
    for q in QUESTIONS:
        choice = answers.get(q["id"])
        for m, inc in q["options"].get(choice, {}).items():
            scores[m] += inc
    total = sum(scores.values())
    return {m: round(v / total, 3) for m, v in scores.items()}


def score_chronotype(answers: dict[str, str]) -> dict:
    """Chronotype self-test -> type and the time slots to suggest for hard study."""
    score = 0
    for q in CHRONOTYPE_QUESTIONS:
        if answers.get(q["id"]) not in q["options"]:
            raise ValueError(f"chronotype answer '{q['id']}' must be one of {list(q['options'])}")
        score += q["options"][answers[q["id"]]]
    kind = "morning" if score <= -3 else "evening" if score >= 3 else "intermediate"
    return {"answers": answers, "score": score, "type": kind, "slots": CHRONOTYPES[kind]}


def set_chronotype(student_id: str, answers: dict[str, str]) -> dict:
    profile = load_profile(student_id)
    profile["stated"]["chronotype"] = score_chronotype(answers)
    save_profile(profile)
    return profile["stated"]["chronotype"]


def set_track(student_id: str, track: str) -> dict:
    """Programme track for the road map: 'advanced', 'applied' or '' (both)."""
    if track and track not in TRACKS:
        raise ValueError(f"track must be one of {list(TRACKS)} or empty")
    profile = load_profile(student_id)
    profile["track"] = track
    save_profile(profile)
    return profile


# ------------------------------------------------------- programme and term ---

def start_terms(today: date | None = None, years: int = 3) -> list[str]:
    """Recent autumn intakes, newest first, as 'YYYY-09'."""
    today = today or date.today()
    newest = today.year if today.month >= 9 else today.year - 1
    return [f"{y}-09" for y in range(newest, newest - years, -1)]


def term_label(term: str) -> str:
    return f"Autumn {term[:4]}" if term.endswith("-09") else term


def current_semester(profile: dict, today: date | None = None) -> int | None:
    """1-4 for a 2-year master: Sep-Jan is an autumn semester, Feb-Aug a spring one."""
    start = profile.get("start_term")
    if not start:
        return None
    today = today or date.today()
    months = (today.year - int(start[:4])) * 12 + today.month - int(start[5:7])
    if months < 0:
        return None
    return min(4, (months // 12) * 2 + (1 if months % 12 < 5 else 2))


def sign_up(name: str, programme: str, start_term: str, track: str, today: date | None = None) -> str:
    """Create an account from programme, start term and track, and enrol the student in this
    semester's core courses. The learning questionnaire can be filled in afterwards."""
    from . import mastery, roadmap  # local imports avoid a cycle
    p = new_profile(name, programme, {}, [], "steady", 25, {f: 3 for f in FOUNDATIONS}, track=track)
    p["start_term"] = start_term
    save_profile(p)
    sem = current_semester(p, today)
    for c in roadmap.programme_courses(track):
        if sem in (1, 2, 4) and c["stage"] == sem and c.get("track"):
            mastery.enroll(p["student_id"], p, c["code"])
    return p["student_id"]


def new_profile(
    name: str,
    programme: str,
    answers: dict[str, str],
    best_times: list[str],
    pace: str,
    session_minutes: int,
    foundations: dict[str, int],
    goals: str = "",
    language: str = "English",
    track: str = "",
    chronotype: dict[str, str] | None = None,
) -> dict:
    """Create and save a profile. `foundations` = self-rating 1 (none) .. 5 (very strong)."""
    sid = storage.slug(name)
    profile = {
        "student_id": sid,
        "name": name,
        "programme": programme,
        "goals": goals,
        "language": language,
        "track": track if track in TRACKS else "",
        "created": datetime.now(timezone.utc).isoformat(),
        "stated": {
            "answers": answers,
            "modalities": score_answers(answers),
            "best_times": best_times,
            "pace": pace,
            "session_minutes": int(session_minutes),
            "foundations": foundations,
            "chronotype": score_chronotype(chronotype) if chronotype else None,
        },
        "observed": {},
    }
    storage.write_json(storage.student_dir(sid) / "profile.json", profile)
    return profile


def load_profile(student_id: str) -> dict:
    p = storage.read_json(storage.student_dir(student_id) / "profile.json", None)
    if p is None:
        raise FileNotFoundError(f"No profile for '{student_id}'. Run onboarding first.")
    return p


def save_profile(profile: dict) -> None:
    storage.write_json(storage.student_dir(profile["student_id"]) / "profile.json", profile)


def time_slot(hour: int) -> str:
    for slot, (lo, hi) in TIME_SLOTS.items():
        if lo <= hour < hi or lo <= hour + 24 < hi:
            return slot
    return "night"


# ---------------------------------------------------------------- observed ---

def log_event(student_id: str, **event) -> dict:
    """Record a study event, e.g. a quiz answer or a finished study block."""
    event.setdefault("ts", datetime.now().astimezone().isoformat(timespec="seconds"))
    storage.append_jsonl(storage.student_dir(student_id) / "sessions.jsonl", event)
    return event


def observed_behaviour(student_id: str, min_n: int = 3) -> dict:
    """Learn from the activity log: when the student studies, and what works.

    Returns accuracy on checks by time slot and by the format the topic was
    studied in, plus raw activity counts. Only buckets with >= min_n
    observations are used for recommendations.
    """
    events = storage.read_jsonl(storage.student_dir(student_id) / "sessions.jsonl")
    activity = defaultdict(int)
    by_slot = defaultdict(list)
    by_mod = defaultdict(list)
    minutes = 0
    for e in events:
        try:
            slot = time_slot(datetime.fromisoformat(e["ts"]).hour)
        except (KeyError, ValueError):
            continue
        activity[slot] += 1
        minutes += e.get("minutes", 0) or 0
        if e.get("type") == "check":
            ok = 1.0 if e.get("correct") else 0.0
            by_slot[slot].append(ok)
            if e.get("modality"):
                by_mod[e["modality"]].append(ok)

    def summarise(d):
        return {k: {"accuracy": round(sum(v) / len(v), 2), "n": len(v)} for k, v in d.items()}

    slot_acc, mod_acc = summarise(by_slot), summarise(by_mod)
    reliable_slots = {k: v for k, v in slot_acc.items() if v["n"] >= min_n}
    reliable_mods = {k: v for k, v in mod_acc.items() if v["n"] >= min_n}
    return {
        "events": len(events),
        "study_minutes": minutes,
        "activity_by_time": dict(activity),
        "accuracy_by_time": slot_acc,
        "accuracy_by_modality": mod_acc,
        "best_time_observed": max(reliable_slots, key=lambda k: reliable_slots[k]["accuracy"]) if reliable_slots else None,
        "best_modality_observed": max(reliable_mods, key=lambda k: reliable_mods[k]["accuracy"]) if reliable_mods else None,
    }


def refresh_observed(student_id: str) -> dict:
    """Recompute everything learned from behaviour and store it in the profile."""
    from . import signals
    profile = load_profile(student_id)
    profile["observed"] = observed_behaviour(student_id)
    profile["learned"] = signals.learner_model(student_id, profile)
    save_profile(profile)
    return profile


def effective_pace(profile: dict) -> str:
    """Pace used for mastery thresholds: learned from behaviour, else the stated one."""
    return profile.get("learned", {}).get("pace", {}).get("learned") or profile["stated"]["pace"]


def effective_modalities(profile: dict) -> list[str]:
    """Formats ranked for this student: questionnaire prior updated by behaviour."""
    learned = profile.get("learned", {}).get("formats", {}).get("learned")
    weights = learned or profile["stated"]["modalities"]
    return sorted(weights, key=weights.get, reverse=True)


def best_study_times(profile: dict) -> dict:
    """When to schedule demanding study: observed accuracy beats the tests and what they said."""
    ob = profile.get("observed", {})
    if ob.get("best_time_observed"):
        return {"slots": [ob["best_time_observed"]], "source": "your check results by time of day"}
    chrono = profile["stated"].get("chronotype")
    stated = profile["stated"].get("best_times") or []
    if chrono:
        both = [s for s in chrono["slots"] if s in stated]
        return {"slots": both or chrono["slots"],
                "source": f"chronotype test ({chrono['type']} type)" + (" and what you said" if both else "")}
    if stated:
        return {"slots": stated, "source": "what you said"}
    return {"slots": ["morning"], "source": "default (no data yet)"}


def requirements(profile: dict) -> str:
    """The profile rendered as the buddy's 'requirements' (goes into its system prompt)."""
    from . import signals
    st, ob, le = profile["stated"], profile.get("observed", {}), profile.get("learned", {})
    lines = [
        f"Student: {profile['name']} ({profile['programme']}). Preferred language: {profile.get('language', 'English')}.",
        f"Goals: {profile.get('goals') or 'not stated'}.",
        "",
        "STATED (onboarding questionnaire):",
        f"- Formats: {', '.join(f'{m} {w:.0%}' for m, w in st['modalities'].items())}.",
        f"- Focuses best: {', '.join(st['best_times']) or 'not stated'}; concentration span ~{st['session_minutes']} min; "
        f"pace: {st['pace']}.",
        "- Self-rated foundations (1-5): " + ", ".join(f"{k} {v}" for k, v in st["foundations"].items()) + ".",
    ]
    if st.get("chronotype"):
        lines.append(f"- Chronotype self-test: {st['chronotype']['type']} type.")
    if profile.get("track"):
        lines.append(f"- Programme track: {TRACKS.get(profile['track'], profile['track'])}.")
    bt = best_study_times(profile)
    lines.append(f"- Schedule demanding study in: {', '.join(bt['slots'])} (from {bt['source']}).")
    if le.get("signals") or ob.get("events"):
        f = le.get("formats", {})
        ranked = ", ".join(f"{m} {f['learned'][m]:.0%}" for m in f.get("ranked", []))
        lines += [
            "",
            f"LEARNED FROM BEHAVIOUR ({le.get('signals', 0)} signals, {ob.get('events', 0)} events) - trust this over STATED as evidence grows:",
            f"- Formats now, best first: {ranked} "
            f"(evidence per format: {f.get('evidence', {})}).",
            f"- Kinds of questions they ask: {le.get('question_style') or 'not enough data'}.",
            f"- Pace: behaves like '{effective_pace(profile)}'.",
            f"- Most active time: {max(ob['activity_by_time'], key=ob['activity_by_time'].get) if ob.get('activity_by_time') else 'unknown'}; "
            f"best accuracy time: {ob.get('best_time_observed') or 'not enough data'}; "
            f"best accuracy format: {ob.get('best_modality_observed') or 'not enough data'}.",
            f"- Where confusion showed up: {le.get('confusion') or 'none yet'}.",
        ]
        if le.get("signals"):
            sh = signals.shifts(le)
            if sh:
                lines.append("- Differences from what they said: " + "; ".join(sh) + ".")
    return "\n".join(lines)
