"""StudyBuddy web app: your study road map and personal study buddy.  Run:  streamlit run app.py"""
from __future__ import annotations

import anthropic
import pandas as pd
import streamlit as st

from studybuddy import catalog, courses, mastery, profile as prof, roadmap, signals, storage
from studybuddy.buddy import StudyBuddy, read_notes

st.set_page_config(page_title="StudyBuddy", page_icon="📚", layout="wide")

# ------------------------------------------------------------------ sidebar ---
st.sidebar.title("📚 StudyBuddy")
students = storage.list_students()
choice = st.sidebar.selectbox("Student", ["➕ New student"] + students,
                              index=1 if students else 0)
student_id = None if choice == "➕ New student" else choice
all_courses = courses.all_courses()
course_id = st.sidebar.selectbox("Course", all_courses, format_func=courses.course_title,
                                 help="Hand-written courses first, then every course of the CBS catalogue "
                                      "(studied concept by concept)") if all_courses else None
st.sidebar.caption("Your data stays in the `data/students/` folder on this machine; "
                   "chat messages are sent to Claude to generate replies.")

tab_me, tab_map, tab_plan, tab_buddy, tab_course = st.tabs(
    ["1 · Know yourself", "2 · My road map", "3 · Course plan", "4 · Study buddy", "5 · Add a course"])
STATUS_ICON = {"mastered": "✅", "solid": "🟢", "weak": "🟠", "untested": "⚪"}

# ------------------------------------------------------- 1. learner profile ---
with tab_me:
    existing = prof.load_profile(student_id) if student_id else None
    st.header("How do you learn?")
    st.write("Answer honestly - there are no right answers. This becomes your buddy's "
             "**requirements**. Your buddy will also learn from what *actually* works for you "
             "as you study, and adjust.")
    with st.form("onboarding"):
        c1, c2 = st.columns(2)
        name = c1.text_input("Name", value=existing["name"] if existing else "")
        programme = c2.text_input("Programme", value=existing["programme"] if existing else "",
                                  placeholder="e.g. MSc Economics, 1st year")
        goals = st.text_area("What do you want to get out of this term?",
                             value=existing.get("goals", "") if existing else "")
        answers = {}
        prev = existing["stated"]["answers"] if existing else {}
        for q in prof.QUESTIONS:
            opts = list(q["options"])
            answers[q["id"]] = st.radio(q["text"], opts,
                                        index=opts.index(prev[q["id"]]) if prev.get(q["id"]) in opts else 0)
        best = st.multiselect(prof.ENERGY_QUESTION["text"], prof.ENERGY_QUESTION["options"],
                              default=existing["stated"]["best_times"] if existing else ["morning"])
        pace_opts = list(prof.PACE_QUESTION["options"])
        pace = st.radio(prof.PACE_QUESTION["text"], pace_opts,
                        format_func=lambda k: prof.PACE_QUESTION["options"][k],
                        index=pace_opts.index(existing["stated"]["pace"]) if existing else 1)
        sess_opts = list(prof.SESSION_QUESTION["options"])
        sess = st.radio(prof.SESSION_QUESTION["text"], sess_opts, horizontal=True,
                        format_func=lambda k: prof.SESSION_QUESTION["options"][k],
                        index=sess_opts.index(str(existing["stated"]["session_minutes"])) if existing else 1)
        track_opts = ["", *prof.TRACKS]
        track = st.radio("Your track (MSc in Economics and Finance)", track_opts, horizontal=True,
                         format_func=lambda k: prof.TRACKS.get(k, "Not sure / both"),
                         index=track_opts.index(existing.get("track", "")) if existing else 0)
        st.markdown("**Quick test: are you a morning or an evening learner?** (optional, 4 questions)")
        prev_chrono = (existing or {}).get("stated", {}).get("chronotype") or {}
        chrono = {}
        for q in prof.CHRONOTYPE_QUESTIONS:
            opts = list(q["options"])
            before = prev_chrono.get("answers", {}).get(q["id"])
            chrono[q["id"]] = st.radio(q["text"], opts, horizontal=True, key=f"chrono_{q['id']}",
                                       index=opts.index(before) if before in opts else None)
        st.markdown("**Rate your background** (1 = never seen it, 5 = very confident)")
        cols = st.columns(len(prof.FOUNDATIONS))
        found = {f: cols[i].slider(f.replace("_", " "), 1, 5,
                                   existing["stated"]["foundations"].get(f, 3) if existing else 3)
                 for i, f in enumerate(prof.FOUNDATIONS)}
        if st.form_submit_button("Save my profile", type="primary"):
            if not name.strip():
                st.error("Please enter a name.")
            else:
                answered = chrono if all(chrono.values()) else None
                p = prof.new_profile(name, programme, answers, best, pace, int(sess), found, goals,
                                     track=track, chronotype=answered)
                if answered is None and prev_chrono:
                    p["stated"]["chronotype"] = prev_chrono
                if existing:  # keep observed history and creation date
                    p["created"], p["observed"] = existing["created"], existing.get("observed", {})
                    prof.save_profile(p)
                st.success(f"Saved! Select **{p['student_id']}** in the sidebar.")
                st.rerun()
    if existing:
        st.subheader("Your buddy's requirements")
        st.code(prof.requirements(prof.refresh_observed(student_id)), language=None)

# ----------------------------------------------------------- 2. road map ---
def show_plan(plan: dict) -> None:
    """One concept's improvement plan as markdown."""
    if plan["fix_first"]:
        st.markdown("**Fix first:** " + ", ".join(f"{STATUS_ICON[f['status']]} {f['label']}"
                                                  for f in plan["fix_first"]))
    st.markdown(f"**Steps, in the formats that work for you** ({', '.join(plan['formats_used'])}):")
    st.markdown("\n".join(f"- *{s['format']}*: {s['do']}" for s in plan["steps"] + [
        {"format": "always", "do": a} for a in plan["always"]]))
    st.markdown(f"**When:** {plan['when']['advice']} *(based on {plan['when']['because']})*")
    if plan["where_taught"]:
        st.markdown("**Where it is taught:** " + "; ".join(
            f"[{t['title']}]({t['url']}) ({t['stage']})" if t.get("url") else t["title"]
            for t in plan["where_taught"]))
    for fmt, items in plan["resources"].items():
        st.markdown(f"**{fmt.capitalize()}:** " + "; ".join(items))


with tab_map:
    if not student_id:
        st.info("Create a profile first (tab 1).")
    elif not catalog.available():
        st.warning("The course catalogue data is missing. Run `python -m graph.build_graph`.")
    else:
        p = prof.refresh_observed(student_id)
        top = st.columns([2, 3])
        track_opts = ["", *prof.TRACKS]
        track = top[0].radio("Track", track_opts, horizontal=True, key="map_track",
                             format_func=lambda k: prof.TRACKS.get(k, "Both").split(" Economics")[0],
                             index=track_opts.index(p.get("track", "")))
        if track != p.get("track", ""):
            prof.set_track(student_id, track)
            st.rerun()
        query = top[1].text_input("Search a concept or course", placeholder="e.g. hypothesis testing, time series")
        rm = roadmap.roadmap(student_id, p)
        totals = rm["totals"]
        cols = st.columns(4)
        for col, status, label in zip(cols, ["mastered", "solid", "weak", "untested"],
                                      ["Mastered", "Solid", "Need work", "Not tested yet"]):
            col.metric(f"{STATUS_ICON[status]} {label}", totals.get(status, 0))

        hits = catalog.search(query) if query else {"concepts": [], "courses": []}
        highlight: dict[str, str] = {}
        if query:
            if not (hits["concepts"] or hits["courses"]):
                st.write("No concept or course matches. Try another word.")
            states = {h["concept"]: mastery.concept_state(mastery.load(student_id), p, h["concept"])
                      for h in hits["concepts"]}
            for h in hits["concepts"][:3]:
                stc = states[h["concept"]]
                for role, key in [("Teaches", "taught_in"), ("Applies", "applied_in"), ("Requires", "required_by")]:
                    for code in h[key]:
                        highlight.setdefault(code, role)
                with st.expander(f"{STATUS_ICON[stc['status']]} **{h['label']}**: {stc['status']}, "
                                 f"mastery {stc['p_known']:.0%}", expanded=h is hits["concepts"][0]):
                    name = lambda code: courses.course_title(code)
                    for label, key in [("Taught in", "taught_in"), ("Applied in", "applied_in"),
                                       ("Expected before", "required_by")]:
                        if h[key]:
                            st.markdown(f"**{label}:** " + "; ".join(name(c) for c in h[key]))
                    if h["builds_on"]:
                        st.markdown("**Builds on:** " + ", ".join(catalog.concepts()[b]["label"]
                                                                 for b in h["builds_on"]))
                    show_plan(roadmap.improvement_plan(student_id, p, h["concept"]))
            for c in hits["courses"]:
                highlight.setdefault(c["code"], "Match")

        st.subheader("Where you need help")
        weak = roadmap.weak_spots(student_id, p, limit=6)
        if not any(w["status"] == "weak" for w in weak):
            st.caption("No proven gaps yet. These concepts matter most on your track but haven't been tested: "
                       "ask your buddy for a diagnostic (*\"test what I know for my courses\"*).")
        for w in weak:
            with st.expander(f"{STATUS_ICON[w['status']]} **{w['label']}**: {w['reasons'][0]}"):
                st.markdown("\n".join(f"- {r}" for r in w["reasons"]))
                show_plan(roadmap.improvement_plan(student_id, p, w["concept"]))
                st.caption(f"In the Study buddy tab, try: *\"Help me get better at {w['label'].lower()}\"*")

        st.subheader(f"Your road map: {rm['track']}")
        st.caption("Readiness = your estimated mastery of what a course expects you to know. "
                   "The bar shows the concepts it teaches that you have mastered. "
                   + ("Courses that use your search are marked ⭐." if query else ""))
        if query and highlight:
            st.checkbox("Hide courses that don't match the search", key="hide_other")
        stages = rm["stages"]
        for row in [stages[:3], stages[3:]]:
            cols = st.columns(len(row)) if row else []
            for col, stage in zip(cols, row):
                with col:
                    st.markdown(f"#### {stage['label']}")
                    ordered = sorted(stage["courses"], key=lambda c: (c["code"] not in highlight,
                                                                     not c["enrolled"]))
                    for c in ordered:
                        if query and highlight and c["code"] not in highlight and st.session_state.hide_other:
                            continue
                        with st.container(border=True):
                            star = f"⭐ {highlight[c['code']]} · " if c["code"] in highlight else ""
                            mark = " · 📘 enrolled" if c["enrolled"] else ""
                            st.markdown(f"{star}**{c['title']}**  \n[{c['code']}]({c['url']}) · "
                                        f"{c['ects']} ECTS{mark}")
                            if c["to_learn"]:
                                st.progress(c["mastered"] / c["to_learn"],
                                            text=f"{c['mastered']}/{c['to_learn']} concepts mastered")
                            if c["readiness"] is not None:
                                extra = f", {c['untested_required']} not tested" if c["untested_required"] else ""
                                st.caption(f"Readiness {c['readiness']:.0%}{extra}")
                            if c["weak"]:
                                st.caption("🟠 " + ", ".join(catalog.concepts()[x]["label"] for x in c["weak"]))

# --------------------------------------------------------------- 3. plan ---
with tab_plan:
    if not (student_id and course_id):
        st.info("Create a profile and pick a course first.")
    else:
        p = prof.refresh_observed(student_id)
        mastery.enroll(student_id, p, course_id)
        plan = mastery.plan(student_id, p, course_id)
        st.header(courses.load_course(course_id)["title"])
        if plan["next"]:
            st.success(f"**Next up:** {plan['next'].get('title', plan['next']['topic'])}")
        sections = [("🔁 Reviews due", "reviews_due"), ("✏️ In progress", "in_progress"),
                    ("🟢 Ready to start", "ready"), ("🔒 Needs prerequisites first", "blocked"),
                    ("✅ Mastered", "mastered")]
        for label, key in sections:
            if plan[key]:
                st.subheader(label)
                for item in plan[key]:
                    c1, c2, c3 = st.columns([3, 4, 2])
                    c1.write(item["title"])
                    c2.progress(min(item["p_known"] / item["target"], 1.0),
                                text=f"mastery {item['p_known']:.0%} / target {item['target']:.0%}")
                    new_pace = c3.selectbox("pace", ["skim", "normal", "deep"],
                                            index=["skim", "normal", "deep"].index(item["pace"]),
                                            key=f"pace_{item['topic']}", label_visibility="collapsed")
                    if new_pace != item["pace"]:
                        mastery.set_pace(student_id, item["topic"], new_pace)
                        st.rerun()
                    if key == "blocked":
                        def topic_name(key):
                            try:
                                return courses.get_topic(course_id, key)["title"]
                            except courses.CourseError:
                                return key
                        st.caption("Missing first: " + ", ".join(topic_name(k) for k in item["missing_prerequisites"]))
        ob = p.get("observed", {})
        st.divider()
        st.subheader("How you learn: what you said vs what your behaviour shows")
        le = p.get("learned", {})
        if not (le.get("signals") or ob.get("events")):
            st.write("Nothing learned yet. Chat with your buddy, ask questions, and rate its answers 👍/👎. "
                     "This section updates as you study.")
        else:
            st.caption(f"Based on {le.get('signals', 0)} signals from your questions, feedback and the buddy's "
                       f"observations, plus {ob.get('events', 0)} logged events. "
                       "Your questionnaire answers are the starting point; your behaviour gradually takes over.")
            f = le["formats"]
            st.bar_chart(pd.DataFrame({"You said": f["stated"], "Your behaviour shows": f["learned"]}),
                         stack=False, x_label="format", y_label="share")
            for line in signals.shifts(le):
                st.write("• " + line)
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Pace", le["pace"]["learned"], delta=None if le["pace"]["learned"] == le["pace"]["stated"]
                      else f"you said {le['pace']['stated']}", delta_color="off")
            act = ob.get("activity_by_time") or {}
            c2.metric("Most active", max(act, key=act.get) if act else "-")
            c3.metric("Best accuracy at", ob.get("best_time_observed") or "need more data")
            c4.metric("Best format (checks)", ob.get("best_modality_observed") or "need more data")
            if le.get("question_style"):
                st.write("**The kinds of questions you ask**")
                st.bar_chart(pd.Series(le["question_style"], name="share"), horizontal=True)
            if le.get("confusion"):
                st.write("**Where you got stuck:** " + ", ".join(f"{k} ({v}x)" for k, v in le["confusion"].items()))
        notes = read_notes(student_id)
        if notes:
            with st.expander("Your buddy's notes about you (you can edit data/students/<you>/notes.md)"):
                st.markdown(notes)

# -------------------------------------------------------------- 4. buddy ---
with tab_buddy:
    if not (student_id and course_id):
        st.info("Create a profile and pick a course first.")
    else:
        key = f"buddy_{student_id}_{course_id}"
        if key not in st.session_state:
            try:
                st.session_state[key] = StudyBuddy(student_id, course_id)
            except Exception as e:
                st.error(f"Could not start the buddy: {e}\n\nSet ANTHROPIC_API_KEY (or run `ant auth login`).")
                st.stop()
        buddy: StudyBuddy = st.session_state[key]
        top = st.columns([6, 1])
        top[0].caption("Try: *\"What should I study today?\"*, *\"Which concepts do I need help with?\"*, "
                       "*\"Test what I know for this course\"*, *\"Make me a podcast episode on IV\"*, "
                       "*\"I have 20 minutes\"*")
        if top[1].button("New chat"):
            buddy.reset()
            st.rerun()
        done = st.session_state.setdefault("feedback_done", set())
        for i, (role, text) in enumerate(buddy.history()):
            with st.chat_message(role):
                st.markdown(text)
                if role == "assistant":
                    fb_key = f"fb_{student_id}_{course_id}_{i}"
                    rating = st.feedback("thumbs", key=fb_key)
                    if rating is not None and fb_key not in done:
                        buddy.feedback(text, positive=bool(rating))  # teaches which formats work for you
                        done.add(fb_key)
        if msg := st.chat_input("Message your study buddy"):
            st.chat_message("user").markdown(msg)
            with st.chat_message("assistant"):
                status = st.status("Thinking...", expanded=False)
                try:
                    reply = buddy.send(msg, on_tool=lambda n, a: status.write(f"🔧 {n} {a}"))
                    status.update(label="Done", state="complete")
                    st.markdown(reply)
                    st.rerun()  # redraw so the new reply gets its feedback buttons
                except (anthropic.AuthenticationError, TypeError):  # TypeError: no credentials found at all
                    status.update(label="Not signed in", state="error")
                    st.error("No valid Claude credentials. Run `ant auth login` or set ANTHROPIC_API_KEY, then restart.")
                except anthropic.RateLimitError:
                    status.update(label="Busy", state="error")
                    st.error("Rate limited - wait a minute and try again.")
                except anthropic.APIConnectionError:
                    status.update(label="Offline", state="error")
                    st.error("Can't reach the Claude API - check your internet connection.")
                except anthropic.APIStatusError as e:
                    status.update(label="Error", state="error")
                    st.error(f"Claude API error ({e.status_code}): {e.message}")

# --------------------------------------------------------- 5. add course ---
with tab_course:
    st.header("Add your own course")
    st.write("Every course is one file: `courses/<id>/course.yaml`. Topics can depend on topics in "
             "other courses (e.g. `linear_algebra.eigen`), so new courses plug into what you already know.")
    with st.form("new_course"):
        cid = st.text_input("Short id", placeholder="macroeconometrics")
        title = st.text_input("Title", placeholder="Macroeconometrics")
        desc = st.text_area("Description")
        if st.form_submit_button("Create from template"):
            try:
                new = courses.create_course(cid, title or cid, desc)
                st.success(f"Created `courses/{new}/course.yaml` - open it and add your topics.")
            except (courses.CourseError, ValueError) as e:
                st.error(str(e))
    with st.expander("Template"):
        st.code((storage.COURSES_DIR / "_template" / "course.yaml").read_text(), language="yaml")
