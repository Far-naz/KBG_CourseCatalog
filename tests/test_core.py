import json
from datetime import date
from types import SimpleNamespace

import pytest

from studybuddy import courses, mastery, profile as prof, storage


@pytest.fixture(autouse=True)
def tmp_data(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path / "data")


def make_student(pace="steady", la=2, name="Ada Test"):
    answers = {q["id"]: list(q["options"])[0] for q in prof.QUESTIONS}  # all 'visual-ish' first options
    found = {f: 3 for f in prof.FOUNDATIONS} | {"linear_algebra": la}
    return prof.new_profile(name, "MSc Economics", answers, ["morning"], pace, 25, found)


def test_all_courses_validate():
    for cid in courses.list_courses():
        courses.load_course(cid)
        for t in courses.load_course(cid)["topics"]:
            for pre in t.get("prerequisites", []):
                courses.get_topic(cid, pre)  # cross-course prerequisites resolve


def test_questionnaire_scores_visual():
    p = make_student()
    m = p["stated"]["modalities"]
    assert abs(sum(m.values()) - 1) < 0.01
    assert max(m, key=m.get) == "visual"


def test_bkt_moves_in_right_direction():
    assert mastery.bkt_update(0.3, True) > 0.3
    assert mastery.bkt_update(0.9, False) < 0.9


def test_fast_student_masters_sooner_than_thorough():
    def checks_needed(pace):
        p = make_student(pace=pace, name=f"student {pace}")
        mastery.enroll(p["student_id"], p, "linear_algebra")
        for n in range(1, 30):
            if mastery.record_check(p["student_id"], p, "linear_algebra.vectors", True)["mastered_on"]:
                return n
    fast = checks_needed("fast")
    thorough = checks_needed("thorough")
    assert fast < thorough


def test_plan_respects_prerequisites_and_reviews():
    p = make_student()
    sid = p["student_id"]
    mastery.enroll(sid, p, "linear_algebra")
    plan = mastery.plan(sid, p, "linear_algebra")
    assert plan["next"]["topic"] == "linear_algebra.vectors"
    assert any(b["topic"] == "linear_algebra.matrices" for b in plan["blocked"])
    day = date(2026, 1, 1)
    while not mastery.record_check(sid, p, "linear_algebra.vectors", True, today=day)["mastered_on"]:
        pass
    plan = mastery.plan(sid, p, "linear_algebra", today=day)
    assert any(r["topic"] == "linear_algebra.matrices" for r in plan["ready"])
    later = mastery.plan(sid, p, "linear_algebra", today=date(2026, 1, 5))
    assert later["next"]["topic"] == "linear_algebra.vectors"  # spaced review due


def test_cross_course_gap_is_flagged():
    p = make_student(la=1)
    mastery.enroll(p["student_id"], p, "econometrics")
    plan = mastery.plan(p["student_id"], p, "econometrics")
    ols = next(b for b in plan["blocked"] if b["topic"] == "econometrics.ols")
    assert "linear_algebra.linear_systems" in ols["missing_prerequisites"]


def test_observed_behaviour():
    p = make_student()
    sid = p["student_id"]
    for i in range(4):
        prof.log_event(sid, type="check", correct=True, modality="practice", ts=f"2026-01-0{i+1}T09:30:00")
        prof.log_event(sid, type="check", correct=i == 0, modality="reading", ts=f"2026-01-0{i+1}T22:30:00")
    ob = prof.observed_behaviour(sid)
    assert ob["best_time_observed"] == "morning"
    assert ob["best_modality_observed"] == "practice"


def test_create_course(tmp_path, monkeypatch):
    import shutil
    cdir = tmp_path / "courses"
    shutil.copytree(storage.COURSES_DIR / "_template", cdir / "_template")
    monkeypatch.setattr(storage, "COURSES_DIR", cdir)
    cid = courses.create_course("Macro Econometrics", "Macroeconometrics", "VARs and local projections.")
    c = courses.load_course(cid)
    assert c["id"] == "macro_econometrics" and c["title"] == "Macroeconometrics"
    assert c["description"] == "VARs and local projections."


# ---------------------------------------------------------------- buddy loop ---

class Block(SimpleNamespace):
    def to_dict(self):
        return dict(vars(self))


class FakeClient:
    """Scripted stand-in for anthropic.Anthropic: one tool call, then a text reply."""

    def __init__(self):
        self.calls = []
        script = [
            SimpleNamespace(stop_reason="tool_use", content=[
                Block(type="tool_use", id="t1", name="record_check",
                      input={"topic": "vectors", "correct": True, "modality": "visual", "question": "dot product"}),
                Block(type="tool_use", id="t2", name="remember", input={"note": "Likes geometric pictures"})]),
            SimpleNamespace(stop_reason="end_turn", content=[Block(type="text", text="Nice - that's right!")]),
        ]
        create = lambda **kw: (self.calls.append({**kw, "messages": list(kw["messages"])}), script.pop(0))[1]
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=create))


def test_buddy_tool_loop():
    from studybuddy.buddy import StudyBuddy, read_notes
    p = make_student()
    fake = FakeClient()
    b = StudyBuddy(p["student_id"], "linear_algebra", client=fake)
    assert b.send("u.v for u=(1,0), v=(0,1) is 0") == "Nice - that's right!"
    assert len(fake.calls) == 2
    second = fake.calls[1]["messages"]
    assert second[-1]["content"][0]["type"] == "tool_result"
    assert len(second[-1]["content"]) == 2  # both results in one message
    assert mastery.load(p["student_id"])["topics"]["linear_algebra.vectors"]["attempts"] == 1
    assert "geometric" in read_notes(p["student_id"])
    first = fake.calls[0]["messages"]
    assert first[0]["role"] == "user" and first[1]["role"] == "system"  # learner model injected after 1st message
    assert "Ada Test" in first[1]["content"] and "<learner_model>" in first[1]["content"]
    assert "Ada Test" not in fake.calls[0]["system"][0]["text"]  # fixed system prompt stays cacheable
    assert fake.calls[0]["system"] == fake.calls[1]["system"]
    # conversation persisted and reloadable
    assert StudyBuddy(p["student_id"], "linear_algebra", client=fake).history()[-1][1] == "Nice - that's right!"


# ------------------------------------------------------- learning from behaviour ---
from studybuddy import signals


def test_message_cues_are_detected():
    p = make_student()
    found = {(e["kind"], e["value"]) for e in signals.track_message(
        p["student_id"], "Why does this work? Can you draw a picture? I'm lost")}
    assert ("question_type", "conceptual") in found
    assert ("format", "visual") in found
    assert ("pace", "slower") in found and ("confusion", "message") in found


def test_behaviour_overrides_questionnaire():
    # questionnaire says 'visual'; the student keeps asking for practice and likes practice replies
    p = make_student(name="Bea")
    sid = p["student_id"]
    assert prof.effective_modalities(prof.refresh_observed(sid))[0] == "visual"
    for _ in range(6):
        signals.track_message(sid, "give me a problem to practice, with numbers")
        signals.record_feedback(sid, "Try this: compute b for X = ...", positive=True)
    signals.record_feedback(sid, "Imagine a picture of the plane...", positive=False)
    p = prof.refresh_observed(sid)
    assert prof.effective_modalities(p)[0] == "practice"
    assert p["learned"]["formats"]["learned"]["visual"] < p["stated"]["modalities"]["visual"]
    assert any("practice more useful" in s for s in signals.shifts(p["learned"]))
    assert "LEARNED FROM BEHAVIOUR" in prof.requirements(p)


def test_learned_pace_changes_mastery_threshold():
    p = make_student(pace="steady", name="Cem")
    sid = p["student_id"]
    before = mastery.threshold(p, {"pace": "normal"})
    for _ in range(4):
        signals.track_message(sid, "I already know this, can we move on faster?")
    p = prof.refresh_observed(sid)
    assert p["learned"]["pace"]["learned"] == "fast"
    assert mastery.threshold(p, {"pace": "normal"}) < before


def test_buddy_signal_tool():
    from studybuddy.buddy import StudyBuddy
    p = make_student(name="Dan")
    b = StudyBuddy(p["student_id"], "econometrics", client=FakeClient())
    b.run_tool("note_learning_signal", {"kind": "format", "value": "listening", "positive": True,
                                        "topic": "iv", "evidence": "podcast-style explanation of IV clicked"})
    model = json.loads(b.run_tool("get_learner_model", {}))
    assert model["formats"]["evidence"]["listening"] == 1
    with pytest.raises(ValueError):
        b.run_tool("note_learning_signal", {"kind": "format", "value": "smell", "positive": True,
                                            "topic": "", "evidence": ""})


def test_reply_format_classifier():
    assert "visual" in signals.reply_formats("| a | b |\n|---|---|\n| 1 | 2 |")
    assert "practice" in signals.reply_formats("Your turn: solve for x.")
    assert "reading" in signals.reply_formats("## OLS\n$$b=(X'X)^{-1}X'y$$")


# ------------------------------------------------------------- Claude Code ---
import subprocess
import sys

from studybuddy import claude_session


def test_hook_only_tracks_the_study_session():
    p = make_student(name="Eva")
    sid = p["student_id"]
    log = lambda: storage.read_jsonl(storage.student_dir(sid) / "sessions.jsonl")
    assert claude_session.on_prompt({"prompt": "fix this bug", "session_id": "S1"}) is None  # no study session
    assert claude_session.on_prompt({"prompt": "/study econometrics eva", "session_id": "S1"}) == "bound"
    claude_session.start(sid, "econometrics")
    assert claude_session.on_prompt({"prompt": "why is X'X invertible?", "session_id": "S1"}) == "tracked"
    assert claude_session.on_prompt({"prompt": "unrelated coding chat", "session_id": "S2"}) is None
    assert any(e.get("value") == "conceptual" for e in log())
    claude_session.end()
    assert claude_session.on_prompt({"prompt": "why?", "session_id": "S1"}) is None


def test_hook_never_blocks_on_bad_input():
    r = subprocess.run([sys.executable, "-m", "studybuddy.claude_session"], input="not json",
                       capture_output=True, text=True, cwd=storage.ROOT)
    assert r.returncode == 0 and r.stdout == ""


def test_mcp_tools_flow():
    from studybuddy import mcp_server as m
    m._current.clear()
    q = json.loads(m.get_questionnaire())
    answers = {x["id"]: x["options"][2] for x in q["format_questions"]}  # 'reading'-style answers
    out = m.create_profile("Finn", "BSc Economics", "learn OLS", answers, ["evening"], "fast", 25,
                           {"linear_algebra": 4})
    assert "Saved profile 'finn'" in out
    with pytest.raises(m.ToolError, match="start_session"):
        m.get_plan()  # no session yet
    ctx = m.start_session("Finn", "econometrics")
    assert "<learner_model>" in ctx and "<plan>" in ctx
    m.record_check("probability_review", True, "reading", "Var(aX)")
    m.rate_explanation(True, ["visual"])
    m.note_learning_signal("question_type", "conceptual", True, "", "asks why first")
    learned = json.loads(m.get_learner_model())
    assert learned["formats"]["evidence"]["visual"] == 1
    assert claude_session.load()["student"] == "finn"
    m.end_session()
    assert claude_session.load() == {}
