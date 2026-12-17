"""An example student with a realistic first semester, for demos.

    python -m studybuddy demo          # (re)create the example student
    streamlit run app.py               # then "Try the demo" on the welcome screen

Maja Example (fictional) started the MSc in Economics and Finance, Applied track,
in September and is near the end of the 1st semester, with exams coming. The
history is generated relative to today, so the demo always looks current:

* strong in linear regression and portfolio theory, solid in corporate finance,
  valuation and game theory;
* weak in hypothesis testing (keeps mixing up p-values), time series and
  derivatives (option pricing);
* said podcasts suit them best, but their check answers are better after
  diagrams; said they are an evening person, but score best in the afternoon.

That gives the web app something to show on every tab: what the student said vs
what their behaviour shows, weak concepts with reasons, reviews due, and a
saved conversation with the buddy.
"""
from __future__ import annotations

import random
import shutil
from datetime import date, datetime, time, timedelta

from . import catalog, mastery, profile as prof, signals, storage

DEMO_NAME = "Maja Example"
DEMO_ID = storage.slug(DEMO_NAME)
PROGRAMME = "MSc in Economics and Finance"
TRACK = "applied"
COURSES = ["KAN-CEAPO1001U", "KAN-CEAPO1002U", "KAN-CEAPO1003U", "KAN-CEAPO1004U"]
CHAT_COURSE = "KAN-CEAPO1004U"

# check answers per concept, oldest first (True = right)
CHECKS = {
    "linear_regression": [True, True, False, True, True, True, True, True],
    "portfolio_theory": [True, True, True, True, True, True],
    "corporate_finance": [True, False, True, True, True],
    "valuation": [True, True, False, True, True, True, True],
    "game_theory": [False, True, True, True],
    "heteroskedasticity": [True, False, True, True, True, True],
    "hypothesis_testing": [True, False, False, True, False, False],
    "time_series": [False, True, False, False],
    "derivatives": [False, False, True, False],
}
CONFUSION = {"hypothesis_testing": ["p-value vs significance level", "what 'reject H0' means",
                                    "one- vs two-sided tests"],
             "time_series": ["stationarity"], "derivatives": ["put-call parity"]}
MESSAGES = [  # (days ago, typed question) - fed through the same cue detector as real messages
    (40, "Can you draw how the efficient frontier is built?"),
    (36, "Explain it like a podcast I can listen to on the bus"),
    (33, "Why does OLS minimise the squared residuals and not the absolute ones?"),
    (29, "Show me a graph of a rejection region"),
    (27, "I'm lost, what does the p-value actually mean?"),
    (22, "Can you give me an example with real numbers?"),
    (18, "Sketch the payoff of a call option please"),
    (15, "I don't get why we need stationarity, confused"),
    (11, "Quiz me on portfolio theory, I think I know this"),
    (8, "Is this going to be on the exam?"),
    (4, "Draw the ACF of a random walk vs white noise"),
]
FEEDBACK = [("visual", True), ("visual", True), ("listening", True), ("reading", False),
            ("visual", True), ("listening", False), ("practice", True), ("reading", False)]
BUDDY_SIGNALS = [
    ("format", "visual", True, "linear_regression", "the projection picture made OLS click"),
    ("format", "listening", False, "hypothesis_testing", "podcast-style explanation of p-values did not stick"),
    ("question_type", "conceptual", True, "", "always asks why before how"),
    ("format", "visual", True, "derivatives", "payoff diagrams helped more than formulas"),
]
NOTES = [
    "Learns best from a picture first, then the formula; asks 'why' before 'how'.",
    "Mixes up the p-value with the significance level; revisit with a picture of the rejection region.",
    "Likes podcast-style recaps for revision on the bus, but checks show diagrams work better for new ideas.",
    "Concentration drops after ~25 minutes, especially late in the evening.",
]
MY_RULES = [  # written by the student into their SKILL.md
    "Picture first, formula second.",
    "No more than one new formula per step.",
    "If I say 'bus mode', give me a podcast-style version I can listen to.",
]
CHAT = [
    ("user", "I'm lost, what does the p-value actually mean?"),
    ("assistant",
     "Let's draw it first, since pictures work well for you.\n\n"
     "```\n"
     "           distribution of the test statistic if H0 is true\n"
     "                         .-''-.\n"
     "                       /        \\\n"
     "                     /            \\\n"
     "        ___________/                \\_______|#####\n"
     "                                            ^ your t = 2.3\n"
     "                                   p-value = shaded area\n"
     "```\n\n"
     "**The p-value is the shaded area**: *if H0 were true*, how often would we see a test statistic "
     "at least as extreme as ours? It is **not** the probability that H0 is true.\n\n"
     "The significance level $\\alpha$ (say 5%) is a line you draw *before* looking at the data. "
     "You reject H0 when the shaded area is smaller than $\\alpha$.\n\n"
     "**Quick check:** your regression gives $p = 0.03$ for a coefficient. At $\\alpha = 0.05$, "
     "do you reject $H_0: \\beta = 0$? And does that mean there is a 3% chance $\\beta = 0$?"),
    ("user", "Yes I reject. And yes, 3% chance that beta is zero?"),
    ("assistant",
     "First part right: $0.03 < 0.05$, so you reject. The second part is the classic trap: the 3% is "
     "computed *assuming* $\\beta = 0$, so it can't also be the probability that $\\beta = 0$.\n\n"
     "Try saying it as: *\"if the true coefficient were zero, data this extreme would turn up only 3% "
     "of the time.\"*\n\n"
     "Want a 10-minute podcast-style recap for the bus, or one more picture-based question first?"),
]


def _at(days_ago: int, hour: int, minute: int = 0) -> datetime:
    d = date.today() - timedelta(days=days_ago)
    return datetime.combine(d, time(hour, minute)).astimezone()


def create_demo_student(force: bool = True) -> str:
    """Create (or recreate) the example student. Returns the student id."""
    folder = storage.DATA_DIR / DEMO_ID
    if folder.exists():
        if not force:
            return DEMO_ID
        shutil.rmtree(folder)
    if not catalog.available():
        raise FileNotFoundError("Course catalogue data missing. Run: python -m graph.build_graph")
    rnd = random.Random(7)  # same demo every time

    answers = {"new_concept": "Someone explaining it out loud (lecture, podcast, friend)",
               "remember": "Re-listening or explaining it aloud to someone",
               "commute": "Listen to a podcast or recorded lecture",
               "stuck": "Draw it"}
    chrono = {"free_wake": "8:30-10:00", "hard_task": "Evening or night",
              "sleepy": "23:30-01:00", "first_hour": "A bit slow"}
    p = prof.new_profile(DEMO_NAME, PROGRAMME, answers, ["evening"], "steady", 25,
                         {"linear_algebra": 3, "calculus": 4, "probability_statistics": 2,
                          "optimization": 3, "programming": 3},
                         goals="Pass the January exams, and really understand econometrics instead of memorising.",
                         track=TRACK, chronotype=chrono)
    p["created"] = _at(105, 10).isoformat()
    p["start_term"] = f"{date.today().year if date.today().month >= 9 else date.today().year - 1}-09"
    p["demo"] = True
    prof.save_profile(p)
    for code in COURSES:
        mastery.enroll(DEMO_ID, p, code)

    # check answers, spread over the last ~7 weeks. Right answers came more often in the
    # afternoon and after a visual explanation; wrong ones in the late evening.
    events = []
    for cid, seq in CHECKS.items():
        first, last = (20, 50) if cid == "portfolio_theory" else (2, 50)  # mastered a while ago: review due
        days = sorted(rnd.sample(range(first, last), len(seq)), reverse=True)
        for d, ok in zip(days, seq):
            hour = rnd.choice([13, 14, 15, 16]) if (ok and rnd.random() < 0.75) or (not ok and rnd.random() < 0.3) \
                else rnd.choice([20, 21, 22])
            mod = rnd.choices(["visual", "listening", "practice", "reading"],
                              weights=[7, 2, 1, 1] if ok else [2, 5, 1, 3])[0]
            events.append((_at(d, hour, rnd.randrange(60)), cid, ok, mod))
    events.sort()
    for ts, cid, ok, mod in events:
        key = catalog.concept_key(cid)
        course = next(c for c in COURSES if key in {f"concepts.{l['concept']}" for l in catalog.course_links(c)})
        mastery.record_check(DEMO_ID, p, key, ok, today=ts.date())
        prof.log_event(DEMO_ID, ts=ts.isoformat(timespec="seconds"), type="check", course=course, topic=key,
                       correct=ok, modality=mod, question=f"check on {catalog.concepts()[cid]['label']}")

    for cid, labels in CONFUSION.items():
        for i, label in enumerate(labels):
            signals.record(DEMO_ID, "confusion", label, "buddy", topic=catalog.concept_key(cid),
                           course=CHAT_COURSE, evidence=label, ts=_at(30 - 6 * i, 21).isoformat())
    for days, text in MESSAGES:
        stamp = _at(days, rnd.choice([14, 15, 21])).isoformat()
        for kind, value in _cues(text):
            signals.record(DEMO_ID, kind, value, "message", course=CHAT_COURSE, chars=len(text), ts=stamp)
    for i, (fmt, ok) in enumerate(FEEDBACK):
        signals.record(DEMO_ID, "format", fmt, "feedback", positive=ok, course=CHAT_COURSE,
                       ts=_at(45 - 5 * i, 15).isoformat())
    for i, (kind, value, ok, cid, ev) in enumerate(BUDDY_SIGNALS):
        signals.record(DEMO_ID, kind, value, "buddy", positive=ok, course=CHAT_COURSE,
                       topic=catalog.concept_key(cid) if cid else "", evidence=ev, ts=_at(38 - 9 * i, 15).isoformat())
    for d in range(3, 50, 4):
        prof.log_event(DEMO_ID, ts=_at(d, rnd.choice([14, 15, 20])).isoformat(), type="study",
                       course=rnd.choice(COURSES), minutes=rnd.choice([20, 25, 30]), modality="visual")

    notes = "".join(f"- {(date.today() - timedelta(days=40 - 9 * i)):%Y-%m-%d} [{CHAT_COURSE}] {n}\n"
                    for i, n in enumerate(NOTES))
    (storage.student_dir(DEMO_ID) / "notes.md").write_text(notes, encoding="utf-8")
    storage.write_json(storage.student_dir(DEMO_ID) / "chats" / f"{CHAT_COURSE}.json",
                       [{"role": r, "content": t} for r, t in CHAT])
    prof.set_output(DEMO_ID, language="English", length="short", maths="words_first", examples="finance",
                    tone="friendly", extras=["diagram", "check_question", "podcast", "exam_tips"])
    prof.refresh_observed(DEMO_ID)
    from . import skillfile
    skillfile.save_rules(DEMO_ID, "\n".join(f"- {r}" for r in MY_RULES))
    return DEMO_ID


def _cues(text: str) -> list[tuple[str, str]]:
    """The cues the message tracker would find, without writing them with today's time."""
    import re
    found = [("format", f) for f, pat in signals.FORMAT_CUES.items() if re.search(pat, text, re.I)]
    found += [("question_type", q) for q, pat in signals.QUESTION_CUES.items() if re.search(pat, text, re.I)]
    if re.search(signals.SLOW_CUES, text, re.I):
        found += [("pace", "slower"), ("confusion", "message")]
    elif re.search(signals.FAST_CUES, text, re.I):
        found.append(("pace", "faster"))
    return found or [("engagement", "message")]


def is_demo(student_id: str | None) -> bool:
    return student_id == DEMO_ID
