"""StudyBuddy web app.  Run:  streamlit run app.py"""
from __future__ import annotations

import anthropic
import pandas as pd
import streamlit as st

from studybuddy import courses, mastery, profile as prof, signals, storage
from studybuddy.buddy import StudyBuddy, read_notes

st.set_page_config(page_title="StudyBuddy", page_icon="📚", layout="wide")

# ------------------------------------------------------------------ sidebar ---
st.sidebar.title("📚 StudyBuddy")
students = storage.list_students()
choice = st.sidebar.selectbox("Student", ["➕ New student"] + students,
                              index=1 if students else 0)
student_id = None if choice == "➕ New student" else choice
all_courses = courses.list_courses()
course_id = st.sidebar.selectbox("Course", all_courses) if all_courses else None
st.sidebar.caption("Your data stays in the `data/` folder on this machine; "
                   "chat messages are sent to Claude to generate replies.")

tab_me, tab_plan, tab_buddy, tab_course = st.tabs(
    ["1 · Know yourself", "2 · My plan", "3 · Study buddy", "4 · Add a course"])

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
        st.markdown("**Rate your background** (1 = never seen it, 5 = very confident)")
        cols = st.columns(len(prof.FOUNDATIONS))
        found = {f: cols[i].slider(f.replace("_", " "), 1, 5,
                                   existing["stated"]["foundations"].get(f, 3) if existing else 3)
                 for i, f in enumerate(prof.FOUNDATIONS)}
        if st.form_submit_button("Save my profile", type="primary"):
            if not name.strip():
                st.error("Please enter a name.")
            else:
                p = prof.new_profile(name, programme, answers, best, pace, int(sess), found, goals)
                if existing:  # keep observed history and creation date
                    p["created"], p["observed"] = existing["created"], existing.get("observed", {})
                    prof.save_profile(p)
                st.success(f"Saved! Select **{p['student_id']}** in the sidebar.")
                st.rerun()
    if existing:
        st.subheader("Your buddy's requirements")
        st.code(prof.requirements(prof.refresh_observed(student_id)), language=None)

# --------------------------------------------------------------- 2. plan ---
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
                        st.caption("Missing: " + ", ".join(item["missing_prerequisites"]))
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
            with st.expander("Your buddy's notes about you (you can edit data/<you>/notes.md)"):
                st.markdown(notes)

# -------------------------------------------------------------- 3. buddy ---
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
        top[0].caption("Try: *\"What should I study today?\"*, *\"I already know OLS, test me\"*, "
                       "*\"Explain IV like a podcast\"*, *\"I have 20 minutes\"*")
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

# --------------------------------------------------------- 4. add course ---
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
