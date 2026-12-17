"""Command line:  python -m studybuddy <command>

  demo                        (re)create the example student "Maja Example"
  onboard                     answer the learning-profile questionnaire
  courses                     list available courses
  plan <student> <course>     show your personal plan for a course
  chat <student> <course>     talk to your study buddy in the terminal
  new-course <id> "<title>"   create a course from the template

  search "<query>"            where is a concept taught, applied, expected? (course catalogue)
  roadmap <student> [track]   your programme road map (track: advanced | applied)
  weak <student> [course]     the concepts you most need help with, and why
  improve <student> <concept> a personal plan to get better at one concept
  skill <student> [--install] write your SKILL.md (how to teach you); --install copies it
                              to ~/.claude/skills/ for Claude Code

<course> can be a hand-written course (courses/), a CBS course code such as
KAN-CEADO1004U, or 'concepts' for the whole concept library.
"""
from __future__ import annotations

import json
import sys

from . import catalog, courses, mastery, profile as prof, roadmap


def ask(prompt: str, options: list[str]) -> str:
    print(f"\n{prompt}")
    for i, o in enumerate(options, 1):
        print(f"  {i}. {o}")
    while True:
        raw = input("> ").strip()
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1]


def onboard() -> None:
    name = input("Your name: ").strip()
    programme = input("Programme (e.g. MSc Economics): ").strip()
    goals = input("Goals for this term: ").strip()
    answers = {q["id"]: ask(q["text"], list(q["options"])) for q in prof.QUESTIONS}
    slots = list(prof.TIME_SLOTS)
    print(f"\n{prof.ENERGY_QUESTION['text']}")
    for i, s in enumerate(slots, 1):
        print(f"  {i}. {s}")
    picks = input("numbers separated by spaces > ").split()
    best = [slots[int(x) - 1] for x in picks if x.isdigit() and 1 <= int(x) <= len(slots)]
    pace = ask(prof.PACE_QUESTION["text"], list(prof.PACE_QUESTION["options"]))
    sess = ask(prof.SESSION_QUESTION["text"], list(prof.SESSION_QUESTION["options"]))
    found = {}
    for f in prof.FOUNDATIONS:
        r = input(f"Confidence in {f.replace('_', ' ')} (1-5): ").strip()
        found[f] = int(r) if r in "12345" and r else 3
    track = input("Track: advanced, applied, or empty if unsure: ").strip().lower()
    chrono = None
    if input("Take the 4-question chronotype check (morning or evening learner)? [y/N] ").strip().lower() == "y":
        chrono = {q["id"]: ask(q["text"], list(q["options"])) for q in prof.CHRONOTYPE_QUESTIONS}
    p = prof.new_profile(name, programme, answers, best, pace, int(sess), found, goals,
                         track=track if track in prof.TRACKS else "", chronotype=chrono)
    print(f"\nSaved profile '{p['student_id']}'.\n\n{prof.requirements(p)}")


def main(argv: list[str]) -> None:
    if not argv or argv[0] in {"-h", "--help", "help"}:
        print(__doc__)
        return
    cmd, args = argv[0], argv[1:]
    if cmd == "demo":
        from .demo import create_demo_student
        print(f"Created example student '{create_demo_student()}'. Run: streamlit run app.py")
    elif cmd == "onboard":
        onboard()
    elif cmd == "courses":
        print("\n".join(f"{c:16} {courses.load_course(c)['title']}" for c in courses.all_courses()))
    elif cmd == "search":
        print(json.dumps(catalog.search(" ".join(args)), indent=2))
    elif cmd == "roadmap":
        p = prof.refresh_observed(args[0])
        print(roadmap.roadmap_text(roadmap.roadmap(args[0], p, track=args[1] if len(args) > 1 else None)))
    elif cmd == "weak":
        p = prof.refresh_observed(args[0])
        for w in roadmap.weak_spots(args[0], p, course=args[1] if len(args) > 1 else None):
            print(f"- {w['label']} [{w['status']}, {w['p_known']:.0%}]: " + "; ".join(w["reasons"]))
    elif cmd == "skill":
        from . import skillfile
        target = skillfile.install(args[0]) if "--install" in args else skillfile.write(args[0])
        print(skillfile.path(args[0]).read_text(encoding="utf-8"))
        print(f"\nWritten to {target}")
    elif cmd == "improve":
        p = prof.refresh_observed(args[0])
        print(roadmap.improvement_text(roadmap.improvement_plan(args[0], p, " ".join(args[1:]))))
    elif cmd == "plan":
        p = prof.refresh_observed(args[0])
        mastery.enroll(args[0], p, args[1])
        print(json.dumps(mastery.plan(args[0], p, args[1]), indent=2))
    elif cmd == "new-course":
        cid = courses.create_course(args[0], args[1] if len(args) > 1 else args[0])
        print(f"Created courses/{cid}/course.yaml - edit it to add topics.")
    elif cmd == "chat":
        from .buddy import StudyBuddy
        buddy = StudyBuddy(args[0], args[1])
        print("Study buddy ready. Type 'quit' to stop.\n")
        while (msg := input("you> ").strip()).lower() not in {"quit", "exit"}:
            if msg:
                print("\nbuddy>", buddy.send(msg, on_tool=lambda n, a: print(f"  [{n}]")), "\n")
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
