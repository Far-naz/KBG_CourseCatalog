"""Learning the student's learning style from behaviour, not just the questionnaire.

The questionnaire is only the *prior*. Every interaction adds evidence:

  source        what it captures                                        weight
  ------------  ------------------------------------------------------  ------
  message       every question the student types: requested formats,      1.0
                question style (why/how/example/proof/exam), pace and
                confusion cues, and the time of day
  buddy         the tutor's own judgement ("the graph made it click",     2.0
                "asks for intuition before formulas")
  feedback      thumbs up/down on a buddy reply, credited to the          1.5
                formats that reply used
  check         right/wrong answers to check questions, credited to     +0.5/-0.25
                the format the topic was taught in

All evidence is appended to the student's activity log (sessions.jsonl) as
`type: "signal"` events, so it is transparent and can be analysed later.
`learner_model()` combines prior + evidence into the current picture.
"""
from __future__ import annotations

import re
from collections import Counter

from . import storage

WEIGHTS = {"message": 1.0, "buddy": 2.0, "feedback": 1.5}
PRIOR_STRENGTH = 8.0  # questionnaire counts as 8 pieces of evidence; behaviour takes over after ~10-20 signals
PACES = ["thorough", "steady", "fast"]

FORMAT_CUES = {
    "visual": r"\b(draw|diagram|picture|graph|plot|visuali[sz]e|sketch|figure|geometr\w*|chart|show me)\b",
    "listening": r"\b(podcast|audio|listen|talk me through|in plain (words|english)|like (a story|you're talking)|conversational|lecture recording)\b",
    "reading": r"\b(notes|summary|summari[sz]e it|textbook|chapter|reading|formal definition|reference)\b",
    "writing": r"\b(let me (write|derive|try)|my own words|flash ?cards?|check my (derivation|answer|proof|summary|work))\b",
    "practice": r"\b(exercises?|practice|quiz me|test me|problems? to|give me a problem|code|python|simulat\w*|numerical example|with numbers)\b",
}
QUESTION_CUES = {
    "conceptual": r"\b(why|intuition|intuitive\w*|what does .{1,40} mean|idea behind|meaning of|big picture)\b",
    "procedural": r"\b(how do (i|you|we)|steps?|compute|calculate|solve|algorithm|procedure)\b",
    "example": r"\b(example|for instance|concrete|real[- ]world|application|applied|in practice)\b",
    "proof": r"\b(prove|proof|show that|rigorous\w*|formally|derivation)\b",
    "exam": r"\b(exam|assignment|grade|deadline|past paper|hand-?in)\b",
}
FAST_CUES = r"\b(i (already )?know (this|that|it)|skip|faster|too (slow|easy|basic)|move on|boring|i've seen this)\b"
SLOW_CUES = r"\b(slow(er)? down|too fast|i'?m lost|confus\w*|don'?t (get|understand|follow)|stuck|overwhelm\w*|step by step|again\?|makes no sense)\b"


def _match(pattern: str, text: str) -> bool:
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


def record(student_id: str, kind: str, value: str, source: str, positive: bool = True,
           weight: float | None = None, **extra) -> dict:
    from .profile import log_event  # local import avoids a cycle
    w = WEIGHTS.get(source, 1.0) if weight is None else weight
    return log_event(student_id, type="signal", kind=kind, value=value, source=source,
                     weight=w if positive else -w, **extra)


def track_message(student_id: str, text: str, course: str = "") -> list[dict]:
    """Read one student message for learning-style cues. Always runs, no model call."""
    found = []
    for fmt, pat in FORMAT_CUES.items():
        if _match(pat, text):
            found.append(("format", fmt))
    for qt, pat in QUESTION_CUES.items():
        if _match(pat, text):
            found.append(("question_type", qt))
    if _match(SLOW_CUES, text):
        found += [("pace", "slower"), ("confusion", "message")]
    elif _match(FAST_CUES, text):
        found.append(("pace", "faster"))
    if not found:  # still counts as activity (time of day, engagement)
        found.append(("engagement", "message"))
    return [record(student_id, k, v, "message", course=course, chars=len(text)) for k, v in found]


def reply_formats(text: str) -> list[str]:
    """Which formats a buddy reply used (so feedback on it can be credited)."""
    fmts = []
    if re.search(r"^\s*\|.*\|\s*$", text, re.M) or re.search(r"[─│┌┐└┘▲▼→←↑↓]", text) \
            or _match(r"\b(picture|imagine|diagram|sketch|graph|plot)\b", text):
        fmts.append("visual")
    if _match(r"(try this|your turn|exercise|quick check|now you|problem:)", text):
        fmts.append("practice")
    if _match(r"(in your own words|write (it )?(down|out)|summari[sz]e)", text):
        fmts.append("writing")
    if text.count("$$") >= 2 or re.search(r"^#{1,4} ", text, re.M):
        fmts.append("reading")
    if not fmts or ("$" not in text and "|" not in text and len(text) > 400):
        fmts.append("listening")  # plain, conversational explanation
    return fmts


def record_feedback(student_id: str, reply_text: str, positive: bool, course: str = "") -> list[dict]:
    return [record(student_id, "format", f, "feedback", positive=positive, course=course)
            for f in reply_formats(reply_text)]


def learner_model(student_id: str, profile: dict) -> dict:
    """Combine questionnaire prior + behavioural evidence into the current learner model."""
    events = storage.read_jsonl(storage.student_dir(student_id) / "sessions.jsonl")
    stated = profile["stated"]["modalities"]
    fmt_score = {m: PRIOR_STRENGTH * w for m, w in stated.items()}
    fmt_evidence = Counter()
    qtypes = Counter()
    pace_score = 0.0
    confusion = Counter()
    for e in events:
        if e.get("type") == "check" and e.get("modality") in fmt_score:
            fmt_score[e["modality"]] += 0.5 if e.get("correct") else -0.25
            fmt_evidence[e["modality"]] += 1
        if e.get("type") != "signal":
            continue
        kind, val, w = e.get("kind"), e.get("value"), float(e.get("weight", 1))
        if kind == "format" and val in fmt_score:
            fmt_score[val] += w
            fmt_evidence[val] += 1
        elif kind == "question_type":
            qtypes[val] += abs(w)
        elif kind == "pace":
            pace_score += abs(w) if val == "faster" else -abs(w)
        elif kind == "confusion":
            confusion[e.get("topic") or e.get("course") or "general"] += 1

    floor = {m: max(v, 0.05 * PRIOR_STRENGTH * min(stated.values())) for m, v in fmt_score.items()}
    total = sum(floor.values())
    learned = {m: round(v / total, 3) for m, v in floor.items()}

    stated_pace = profile["stated"]["pace"]
    steps = int(min(2, abs(pace_score) // 3)) * (1 if pace_score > 0 else -1)
    learned_pace = PACES[max(0, min(2, PACES.index(stated_pace) + steps))] if stated_pace in PACES else stated_pace

    qtotal = sum(qtypes.values())
    return {
        "signals": sum(1 for e in events if e.get("type") == "signal"),
        "formats": {"stated": stated, "learned": learned, "evidence": dict(fmt_evidence),
                    "ranked": sorted(learned, key=learned.get, reverse=True)},
        "question_style": {k: round(v / qtotal, 2) for k, v in qtypes.most_common()} if qtotal else {},
        "pace": {"stated": stated_pace, "learned": learned_pace, "score": round(pace_score, 1)},
        "confusion": dict(confusion.most_common(5)),
    }


def shifts(model: dict, min_change: float = 0.05) -> list[str]:
    """Human-readable differences between what the student said and what we observe."""
    out = []
    st, le = model["formats"]["stated"], model["formats"]["learned"]
    for m in sorted(le, key=lambda m: abs(le[m] - st[m]), reverse=True):  # biggest surprises first
        d = le[m] - st[m]
        if abs(d) >= min_change:
            out.append(f"{m} {'more' if d > 0 else 'less'} useful than stated ({st[m]:.0%} -> {le[m]:.0%})")
    if model["pace"]["learned"] != model["pace"]["stated"]:
        out.append(f"pace: said '{model['pace']['stated']}', behaves '{model['pace']['learned']}'")
    return out
