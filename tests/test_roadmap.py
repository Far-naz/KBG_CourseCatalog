"""The bridge between StudyBuddy and the course catalogue: packs, concept mastery, road map."""
import json

import pytest

from studybuddy import catalog, courses, mastery, profile as prof, roadmap, storage
from studybuddy.buddy import BuddyTools

pytestmark = pytest.mark.skipif(not catalog.available(), reason="run python -m graph.build_graph first")

TEACHING = "KAN-CEAPO1004U"   # Applied Econometrics (applied track, 1st semester)
LATER = "KAN-CEAPV2505U"      # Econometric Analysis of Firm Data (elective)


@pytest.fixture(autouse=True)
def tmp_data(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path / "data")


def student(name="Lea Test", listening=True, chrono="evening", track="applied"):
    answers = {q["id"]: list(q["options"])[1 if listening else 0] for q in prof.QUESTIONS}
    pick = 3 if chrono == "evening" else 0
    chronotype = {q["id"]: list(q["options"])[pick] for q in prof.CHRONOTYPE_QUESTIONS} if chrono else None
    found = {f: 3 for f in prof.FOUNDATIONS}
    return prof.new_profile(name, "MSc EcFin", answers, ["morning"], "steady", 25, found,
                            track=track, chronotype=chronotype)


def test_every_catalogue_course_is_a_valid_pack():
    assert len(catalog.catalog_courses()) >= 30
    for code in catalog.catalog_courses():
        pack = courses.load_course(code)
        for t in pack["topics"]:
            assert catalog.concept_of(t["id"]) in catalog.concepts() or t["id"] == "overview"
            for pre in t["prerequisites"]:
                courses.get_topic(code, pre)  # resolves into the concept library
    lib = courses.load_course(catalog.CONCEPT_COURSE)
    assert len(lib["topics"]) == len(catalog.concepts())


def test_hand_written_concept_tags_are_known():
    tags = courses.concept_tags()
    assert "econometrics.ols" in tags["linear_regression"]
    for cid in tags:
        assert cid in catalog.concepts()


def test_unknown_concept_tag_is_rejected():
    bad = {"id": "x", "title": "X", "topics": [{"id": "a", "title": "A", "concepts": ["no_such_concept"]}]}
    with pytest.raises(courses.CourseError):
        courses.validate(bad, "x")


def test_search_finds_concepts_by_alias():
    hits = catalog.search("OLS")["concepts"]
    assert hits[0]["concept"] == "linear_regression"
    assert hits[0]["taught_in"]
    assert catalog.search("Applied Econometrics")["courses"][0]["code"] == TEACHING


def test_mastery_is_shared_between_courses():
    p = student()
    sid = p["student_id"]
    mastery.enroll(sid, p, TEACHING)
    mastery.enroll(sid, p, LATER)
    for _ in range(8):
        mastery.record_check(sid, p, "concepts.linear_regression", True)
    later = mastery.plan(sid, p, LATER)
    done = {i["topic"] for i in later["mastered"]}
    assert "concepts.linear_regression" in done  # proven once, counts in the later course too


def test_hand_written_topics_count_for_the_concept():
    p = student()
    sid = p["student_id"]
    mastery.enroll(sid, p, "econometrics")
    for _ in range(6):
        mastery.record_check(sid, p, "econometrics.inference", True)
    st = mastery.concept_state(mastery.load(sid), p, "hypothesis_testing")
    assert st["attempts"] == 6 and st["status"] in ("solid", "mastered")
    assert st["from_topics"] == ["econometrics.inference"]


def test_weak_concept_ranks_above_untested_and_mastered_is_left_out():
    p = student()
    sid = p["student_id"]
    mastery.enroll(sid, p, TEACHING)
    for ok in (False, False, True, False):
        mastery.record_check(sid, p, "concepts.time_series", ok)
    for _ in range(10):
        mastery.record_check(sid, p, "concepts.linear_regression", True)
    weak = roadmap.weak_spots(sid, p, limit=20)
    assert weak[0]["concept"] == "time_series" and weak[0]["status"] == "weak"
    assert "1 of 4" in weak[0]["reasons"][0]
    assert "linear_regression" not in {w["concept"] for w in weak}
    in_course = roadmap.weak_spots(sid, p, course=TEACHING, limit=50)
    course_concepts = {l["concept"] for l in catalog.course_links(TEACHING)}
    assert {w["concept"] for w in in_course} <= course_concepts


def test_roadmap_follows_track_and_shows_progress():
    p = student(track="applied")
    sid = p["student_id"]
    rm = roadmap.roadmap(sid, p)
    codes = {c["code"] for s in rm["stages"] for c in s["courses"]}
    assert TEACHING in codes and "KAN-CEADO1004U" not in codes  # other track's core course removed
    assert "KAN-CEADV2401U" in codes                             # electives stay
    assert [s["stage"] for s in rm["stages"]][:2] == [0, 9]      # prerequisites first
    both = roadmap.roadmap(sid, p, track="")
    assert "KAN-CEADO1004U" in {c["code"] for s in both["stages"] for c in s["courses"]}
    assert "Applied Economics and Finance" in roadmap.roadmap_text(rm)


def test_improvement_plan_follows_formats_and_time():
    p = student(listening=True, chrono="evening")
    sid = p["student_id"]
    plan = roadmap.improvement_plan(sid, prof.refresh_observed(sid), "hypothesis testing")
    assert plan["concept"] == "hypothesis_testing"
    assert plan["formats_used"][0] == "listening"
    assert plan["steps"][0]["format"] == "listening" and "podcast" in plan["steps"][0]["do"]
    assert any(s["format"] == "practice" for s in plan["steps"])  # everyone tests themselves
    assert plan["when"]["slots"] == ["afternoon", "evening"]
    assert plan["where_taught"] and plan["resources"].get("reading")
    assert "probability_distributions" in {f["concept"] for f in plan["fix_first"]}
    assert "Hypothesis testing" in roadmap.improvement_text(plan)


def test_chronotype_and_observed_time():
    assert prof.score_chronotype({q["id"]: list(q["options"])[0] for q in prof.CHRONOTYPE_QUESTIONS})["type"] == "morning"
    assert prof.score_chronotype({q["id"]: list(q["options"])[3] for q in prof.CHRONOTYPE_QUESTIONS})["type"] == "evening"
    with pytest.raises(ValueError):
        prof.score_chronotype({"free_wake": "noon"})
    p = student(chrono=None)
    assert prof.best_study_times(p)["source"] == "what you said"
    p["observed"] = {"best_time_observed": "night"}
    assert prof.best_study_times(p)["slots"] == ["night"]  # behaviour beats tests and self-report


def test_diagnostic_starts_with_prior_knowledge():
    p = student(track="")
    sid = p["student_id"]
    diag = roadmap.diagnostic(sid, p, course="KAN-CEADO1004U", n=4)
    required = {l["concept"] for l in catalog.course_links("KAN-CEADO1004U") if l["role"] == "REQUIRES"}
    assert diag and catalog.concept_of(diag[0]["topic"]) in required
    assert all(d["topic"].startswith("concepts.") for d in diag)


def test_format_experiment_explores_least_tested_format():
    p = student(listening=True)
    exp = roadmap.format_experiment(p)
    assert exp["best_format"] == "listening" and exp["try"] != "listening"


def test_buddy_tools_reach_the_road_map():
    p = student()
    t = BuddyTools(p["student_id"], TEACHING)
    out = json.loads(t.run_tool("record_check", {"topic": "concepts.hypothesis_testing", "correct": False,
                                                 "modality": "listening", "question": "p-value meaning"}))
    assert out["topic"] == "concepts.hypothesis_testing"
    assert json.loads(t.run_tool("search_catalog", {"query": "time series"}))["concepts"]
    assert "1st semester" in t.run_tool("get_roadmap", {})
    weak = json.loads(t.run_tool("find_weak_concepts", {"scope": "course"}))
    assert weak[0]["concept"] == "hypothesis_testing"
    assert "Steps" in t.run_tool("how_to_improve", {"concept": "hypothesis_testing"})
    assert json.loads(t.run_tool("get_diagnostic", {}))
    assert json.loads(t.run_tool("suggest_format_experiment", {}))["try"]
    chrono = {q["id"]: list(q["options"])[0] for q in prof.CHRONOTYPE_QUESTIONS}
    assert json.loads(t.run_tool("save_chronotype", chrono))["type"] == "morning"
    assert "Chronotype self-test: morning" in prof.requirements(t.profile)


def test_mcp_lists_cbs_courses_and_new_tools():
    from studybuddy import mcp_server
    listing = json.loads(mcp_server.list_students_and_courses())
    assert TEACHING in listing["cbs_courses"] and listing["concept_library"] == "concepts"
    assert "chronotype_check (optional, 4 quick questions)" in json.loads(mcp_server.get_questionnaire())


def test_course_plan_uses_what_was_learned_elsewhere():
    p = student()
    sid = p["student_id"]
    mastery.enroll(sid, p, "econometrics")
    for _ in range(8):
        mastery.record_check(sid, p, "econometrics.ols", True)
    plan = mastery.plan(sid, p, TEACHING)
    assert "concepts.linear_regression" in {i["topic"] for i in plan["mastered"]}


def test_demo_student_tells_the_story():
    from studybuddy import demo
    sid = demo.create_demo_student()
    p = prof.load_profile(sid)
    assert p["observed"]["best_time_observed"] == "afternoon"          # said evening, scores best in the afternoon
    assert p["learned"]["formats"]["ranked"][0] == "visual"            # said listening, diagrams work better
    assert p["stated"]["chronotype"]["type"] == "evening"
    weak = [w["concept"] for w in roadmap.weak_spots(sid, p, limit=3)]
    assert {"hypothesis_testing", "time_series", "derivatives"} <= set(weak)
    assert mastery.load(sid)["courses"] == demo.COURSES
    assert any(mastery.plan(sid, p, c)["reviews_due"] for c in demo.COURSES)
    assert demo.create_demo_student(force=False) == sid


def test_sign_up_enrols_this_semesters_courses():
    from datetime import date
    sid = prof.sign_up("Noor Test", "MSc in Economics and Finance", "2026-09", "advanced", today=date(2026, 12, 1))
    p = prof.load_profile(sid)
    assert prof.current_semester(p, date(2026, 12, 1)) == 1
    enrolled = mastery.load(sid)["courses"]
    assert enrolled and all(catalog.catalog_courses()[c]["stage"] == 1 for c in enrolled)
    assert all(catalog.track_key(catalog.catalog_courses()[c]["track"]) == "advanced" for c in enrolled)
    assert prof.current_semester(p, date(2027, 3, 1)) == 2


def test_student_skill_file(tmp_path):
    import zipfile, io
    from studybuddy import skillfile
    p = student(name="Kim Test", listening=True, chrono="evening")
    sid = p["student_id"]
    mastery.enroll(sid, p, TEACHING)
    prof.set_output(sid, language="Danish", length="short", extras=["podcast", "check_question"])
    text = skillfile.render(sid)
    assert text.startswith("---\nname: study-buddy-kim-test\ndescription: How to teach Kim Test")
    assert "answer in Danish" in text and "technical terms in English" in text
    assert "Short: the key idea" in text and "podcast-style episodes" in text
    assert "| listening |" in text and "Best time for demanding study:** afternoon or evening" in text
    assert courses.course_title(TEACHING) in text
    # the student's own rules survive regeneration and are read back
    skillfile.save_rules(sid, "- Picture first\n- No jargon")
    skillfile.write(sid)
    assert skillfile.read_rules(sid) == "- Picture first\n- No jargon"
    with pytest.raises(ValueError):
        prof.set_output(sid, length="endless")
    # the buddy reads it, and can update it
    t = BuddyTools(sid, TEACHING)
    assert "<student_skill>" in t.learner_context() and "- No jargon" in t.learner_context()
    t.run_tool("add_my_rule", {"rule": "Bus mode = podcast version"})
    assert skillfile.read_rules(sid).endswith("- Bus mode = podcast version")
    t.run_tool("set_output_preferences", {"language": "", "length": "detailed", "maths": "", "examples": "",
                                          "tone": "direct", "extras": []})
    after = skillfile.path(sid).read_text()
    assert "Detailed: every step justified" in after and "answer in Danish" in after  # unchanged fields kept
    # zip layout for Claude.ai and install for Claude Code
    names = zipfile.ZipFile(io.BytesIO(skillfile.zip_bytes(sid))).namelist()
    assert names == ["study-buddy-kim-test/SKILL.md"]
    dest = skillfile.install(sid, skills_dir=tmp_path)
    assert dest == tmp_path / "study-buddy-kim-test" / "SKILL.md" and dest.read_text().startswith("---")
