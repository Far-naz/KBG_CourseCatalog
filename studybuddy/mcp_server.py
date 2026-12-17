"""StudyBuddy tools for Claude Code (an MCP server).

Claude Code itself becomes the study buddy: it uses these tools to read the
student's learner model and plan, record answers and learning signals, and
keep memories. All data is the same as the web app's (data/students/<student>/).

Run by Claude Code via .mcp.json:  python -m studybuddy.mcp_server
"""
from __future__ import annotations

import json

import functools

try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as _Server
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server
    from mcp.server.fastmcp.exceptions import ToolError

from . import catalog, claude_session, courses, profile as prof, roadmap, signals, storage
from .buddy import BuddyTools

server = _Server(
    "studybuddy",
    instructions="Personal study-buddy tools. Call start_session(student, course) first; the other study "
                 "tools act on that student and course. Use /study for the full tutoring guidance.",
)
_current: dict[str, BuddyTools] = {}


def tool(fn):
    """Register a tool; pass our error messages through to Claude so it can correct itself."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (ValueError, KeyError, FileNotFoundError) as e:  # CourseError is a ValueError
            raise ToolError(str(e)) from None
    server.tool()(wrapper)
    return wrapper


def _tools() -> BuddyTools:
    if "t" not in _current:
        state = claude_session.load()
        if state.get("student") and state.get("course"):
            _current["t"] = BuddyTools(state["student"], state["course"])
        else:
            raise ValueError("No study session. Call start_session(student, course) first.")
    return _current["t"]


# ------------------------------------------------------------ setup tools ---

@tool
def list_students_and_courses() -> str:
    """List existing student profiles and available courses."""
    cbs = {code: c["title"] for code, c in catalog.catalog_courses().items()}
    return json.dumps({"students": storage.list_students(), "courses": courses.list_courses(),
                       "concept_library": catalog.CONCEPT_COURSE if cbs else None,
                       "cbs_courses": cbs,
                       "tracks": prof.TRACKS})


@tool
def get_questionnaire() -> str:
    """Get the onboarding questionnaire (questions and allowed answers) to ask a new student, one question at a time."""
    return json.dumps({
        "format_questions": [{"id": q["id"], "text": q["text"], "options": list(q["options"])} for q in prof.QUESTIONS],
        "best_times": {"text": prof.ENERGY_QUESTION["text"], "options": prof.ENERGY_QUESTION["options"]},
        "pace": {"text": prof.PACE_QUESTION["text"], "options": prof.PACE_QUESTION["options"]},
        "session_minutes": {"text": prof.SESSION_QUESTION["text"], "options": [int(k) for k in prof.SESSION_QUESTION["options"]]},
        "foundations": {"text": "Self-rating 1 (never seen it) to 5 (very confident)", "areas": prof.FOUNDATIONS},
        "track": {"text": "Which track of the MSc in Economics and Finance are you on? (empty if unsure)",
                  "options": prof.TRACKS},
        "chronotype_check (optional, 4 quick questions)": [
            {"id": q["id"], "text": q["text"], "options": list(q["options"])} for q in prof.CHRONOTYPE_QUESTIONS],
    })


@tool
def create_profile(name: str, programme: str, goals: str, answers: dict[str, str], best_times: list[str],
                   pace: str, session_minutes: int, foundations: dict[str, int], track: str = "",
                   chronotype: dict[str, str] | None = None) -> str:
    """Save a new student's profile from the questionnaire. `answers` maps each format question id to the exact
    option text the student chose; best_times, pace and session_minutes use the questionnaire's options;
    foundations maps each area to 1-5. track: 'advanced', 'applied' or ''. chronotype (optional): question id ->
    exact option text of the chronotype check."""
    if track and track not in prof.TRACKS:
        raise ValueError(f"track must be one of {list(prof.TRACKS)} or empty")
    if chronotype:
        prof.score_chronotype(chronotype)  # validates
    for q in prof.QUESTIONS:
        if answers.get(q["id"]) not in q["options"]:
            raise ValueError(f"answers['{q['id']}'] must be one of {list(q['options'])}")
    if pace not in prof.PACE_QUESTION["options"]:
        raise ValueError(f"pace must be one of {list(prof.PACE_QUESTION['options'])}")
    bad = [t for t in best_times if t not in prof.TIME_SLOTS]
    if bad:
        raise ValueError(f"unknown best_times {bad}; use {list(prof.TIME_SLOTS)}")
    found = {f: max(1, min(5, int(foundations.get(f, 3)))) for f in prof.FOUNDATIONS}
    p = prof.new_profile(name, programme, answers, best_times, pace, int(session_minutes), found, goals,
                         track=track, chronotype=chronotype or None)
    return f"Saved profile '{p['student_id']}'.\n\n{prof.requirements(p)}"


@tool
def new_course(course_id: str, title: str, description: str = "") -> str:
    """Create a new course file from the template (courses/<id>/course.yaml); then add topics by editing it."""
    cid = courses.create_course(course_id, title, description)
    return f"Created courses/{cid}/course.yaml. Edit it to add topics (see courses/_template/course.yaml)."


@tool
def start_session(student: str, course: str) -> str:
    """Start (or switch) the study session. Returns the learner model, memory, course map and plan.
    Read it carefully: it says how this student learns. course: a hand-written course id, a CBS course
    code from the catalogue (e.g. KAN-CEADO1004U), or 'concepts' for the whole concept library."""
    if storage.slug(student) not in storage.list_students():
        raise ValueError(f"No profile '{student}'. Existing: {storage.list_students()}. Onboard them first.")
    t = BuddyTools(student, course)
    _current["t"] = t
    claude_session.start(t.student_id, t.course_id)
    from . import mastery
    plan = mastery.plan(t.student_id, t.profile, t.course_id)
    return (f"{t.learner_context()}\n\n<course>\n{courses.course_map(t.course_id)}\n</course>\n\n"
            f"<plan>\n{json.dumps(plan, indent=1)}\n</plan>")


@tool
def end_session() -> str:
    """End the study session (stops tracking this conversation's messages)."""
    _current.clear()
    claude_session.end()
    return "Session ended."


# ------------------------------------------------------------ study tools ---

@tool
def get_plan() -> str:
    """The student's plan for the course: reviews due, in progress, ready, blocked by prerequisites, mastered."""
    return _tools().run_tool("get_plan", {})


@tool
def get_topic(topic: str) -> str:
    """A topic's objectives, prerequisites, key ideas, resources per format, and the student's mastery of it."""
    return _tools().run_tool("get_topic", {"topic": topic})


@tool
def record_check(topic: str, correct: bool, modality: str, question: str) -> str:
    """Record the student's answer to ONE check question you asked (correct only if fully right).
    modality = format the topic was mainly taught in: visual|listening|reading|writing|practice."""
    if modality not in prof.MODALITIES:
        raise ValueError(f"modality must be one of {list(prof.MODALITIES)}")
    return _tools().run_tool("record_check", {"topic": topic, "correct": correct, "modality": modality,
                                              "question": question})


@tool
def set_topic_pace(topic: str, pace: str) -> str:
    """Make a topic faster ('skim'), normal, or slower ('deep')."""
    return _tools().run_tool("set_topic_pace", {"topic": topic, "pace": pace})


@tool
def note_learning_signal(kind: str, value: str, positive: bool, topic: str, evidence: str) -> str:
    """Record evidence about HOW this student learns, observed in the conversation.
    kind: format (value visual|listening|reading|writing|practice), question_type (conceptual|procedural|example|
    proof|exam), pace (faster|slower), confusion or engagement (short label). positive=False if the evidence
    counts against the value. topic may be empty. evidence: one short line."""
    if kind not in {"format", "question_type", "pace", "confusion", "engagement"}:
        raise ValueError("kind must be format, question_type, pace, confusion or engagement")
    return _tools().run_tool("note_learning_signal", {"kind": kind, "value": value, "positive": positive,
                                                      "topic": topic, "evidence": evidence})


@tool
def rate_explanation(helpful: bool, formats: list[str]) -> str:
    """Record the student's own verdict on your last explanation (e.g. after asking 'did that help?').
    formats = the formats that explanation used (visual|listening|reading|writing|practice)."""
    t = _tools()
    bad = [f for f in formats if f not in prof.MODALITIES]
    if bad or not formats:
        raise ValueError(f"formats must be a non-empty subset of {list(prof.MODALITIES)}")
    for f in formats:
        signals.record(t.student_id, "format", f, "feedback", positive=helpful, course=t.course_id)
    return "recorded"


@tool
def get_learner_model() -> str:
    """Up-to-date learner model: stated vs learned formats, question style, pace, active times, confusion."""
    return _tools().run_tool("get_learner_model", {})


@tool
def remember(note: str) -> str:
    """Save one short, durable observation about how this student learns (no sensitive personal data)."""
    return _tools().run_tool("remember", {"note": note})


@tool
def log_study_block(topic: str, minutes: int, modality: str) -> str:
    """Log a finished block of study (used to learn when and how the student studies best)."""
    return _tools().run_tool("log_study_block", {"topic": topic, "minutes": minutes, "modality": modality})


# ------------------------------------------------------ student skill tools ---

@tool
def get_student_skill() -> str:
    """The student's SKILL.md (how to teach them), regenerated from the latest data."""
    from . import skillfile
    t = _tools()
    return skillfile.path(t.student_id).read_text(encoding="utf-8") if skillfile.write(t.student_id) else ""


@tool
def set_output_preferences(language: str = "", length: str = "", maths: str = "", examples: str = "",
                           tone: str = "", extras: list[str] | None = None) -> str:
    """Save how the student wants answers to look; leave a field empty to keep it.
    length: short|medium|detailed; maths: latex|words_first|minimal; examples: finance|business|everyday|data;
    tone: friendly|direct|academic; extras (full new list): check_question, summary, podcast, flashcards,
    diagram, exam_tips."""
    return _tools().run_tool("set_output_preferences", {"language": language, "length": length, "maths": maths,
                                                        "examples": examples, "tone": tone,
                                                        "extras": extras or []})


@tool
def add_my_rule(rule: str) -> str:
    """Add one rule, in the student's words, to 'My own rules' in their SKILL.md."""
    return _tools().run_tool("add_my_rule", {"rule": rule})


# ---------------------------------------------------------- road map tools ---

@tool
def search_catalog(query: str) -> str:
    """Search the CBS course catalogue: which courses teach, apply or expect a concept; or find a course."""
    return json.dumps(catalog.search(query))


@tool
def get_roadmap(track: str = "") -> str:
    """The student's programme road map: every course of their track by semester, with readiness, concepts
    mastered and weak concepts. track: 'advanced', 'applied', or '' for the profile's track."""
    t = _tools()
    return roadmap.roadmap_text(roadmap.roadmap(t.student_id, t.profile, track=track or None))


@tool
def find_weak_concepts(scope: str = "programme") -> str:
    """Concepts the student most needs help with, ranked, with the reasons. scope: 'programme' or 'course'."""
    if scope not in {"programme", "course"}:
        raise ValueError("scope must be 'programme' or 'course'")
    return _tools().run_tool("find_weak_concepts", {"scope": scope})


@tool
def how_to_improve(concept: str) -> str:
    """A personal plan for one concept: steps in the student's best formats, foundations to fix first,
    courses and literature that teach it, and when and how long to study."""
    return _tools().run_tool("how_to_improve", {"concept": concept})


@tool
def get_diagnostic() -> str:
    """Concepts not yet checked for this student (prior knowledge first), with the level the courses expect.
    Ask ONE short question per concept and record_check each answer."""
    return _tools().run_tool("get_diagnostic", {})


@tool
def suggest_format_experiment() -> str:
    """Which format to try next to discover what works for this student, and how to run the comparison."""
    return _tools().run_tool("suggest_format_experiment", {})


@tool
def save_chronotype(answers: dict[str, str]) -> str:
    """Save the chronotype check (morning or evening learner): question id -> exact option text
    (see get_questionnaire). Returns the type and the best times to schedule demanding study."""
    return _tools().run_tool("save_chronotype", answers)


@tool
def set_track(track: str) -> str:
    """Set the student's programme track for the road map: 'advanced', 'applied' or '' (both)."""
    t = _tools()
    prof.set_track(t.student_id, track)
    t.profile = prof.refresh_observed(t.student_id)
    return f"Track set to {prof.TRACKS.get(track, 'both tracks')}."


def main() -> None:
    server.run()


if __name__ == "__main__":
    main()
