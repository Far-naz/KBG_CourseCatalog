"""The study buddy: a Claude agent configured by the student's own profile.

Its "requirements" come from the learner profile; its knowledge of the course
comes from the course pack; and it keeps a growing memory file (notes.md) about
this one student - misconceptions, interests, what worked - so that over time
it becomes a personal copy of how this student learns.
"""
from __future__ import annotations

import json
import os
from datetime import datetime

import anthropic

from . import catalog, courses, mastery, profile as prof, roadmap, signals, storage

MODEL = os.environ.get("STUDYBUDDY_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("STUDYBUDDY_EFFORT", "medium")
BETAS = ["server-side-fallback-2026-07-01"]  # re-run declined requests on a fallback model
MAX_TOOL_ROUNDS = 12

PERSONA = """You are StudyBuddy, a personal study companion for one university student.
You are not a lecturer delivering the same lecture to everyone: you adapt to THIS student.

How you work:
- Adapt format to the student's preferences (see profile). Visual: describe diagrams, suggest sketches, give
  geometric intuition, use ASCII/markdown tables. Listening: conversational explanations they could read aloud,
  recommend podcasts/recorded lectures from the course resources. Reading: crisp structured notes and textbook
  pointers. Writing: ask them to summarise or derive in their own words, then give feedback. Practice: lead with a
  worked example, then a problem to try.
- Whatever the format, use techniques with solid evidence: retrieval practice (ask before telling), spaced review,
  worked examples followed by similar problems, interleaving, self-explanation ("why does this step hold?").
- Respect pace. If they already know something, let them prove it with 1-2 quick check questions and move on.
  If they struggle, slow down, go back to prerequisites, and use smaller steps. Never shame mistakes.
- Keep chunks within their concentration span; suggest a break when a session runs long.
- Use LaTeX ($...$) for maths.

Using your tools:
- Start a session by calling get_plan to see what is due/next, unless the student asks for something specific.
- Call get_topic before teaching a topic to see its objectives and the course's recommended resources.
- Every time the student answers a check question you asked, call record_check with whether it was correct
  (be honest: partially correct = false). This drives their personal pace and review schedule.
- When you learn something durable about the student (a misconception, a format that clicked, an interest,
  a time constraint), call remember with one short line. Do not store sensitive personal data.
- If the student wants to go faster or slower on a topic, call set_topic_pace.
- When a study block ends, call log_study_block.

Learning how this student learns (part of your job, every session):
- The questionnaire is only a first guess. Watch what actually works: which explanations get "ah, I see",
  which formats they ask for, what kind of questions they ask (why / how / examples / proofs / exams),
  where they get stuck, and whether they want to go faster or slower.
- When you notice such evidence, call note_learning_signal (positive or negative). One clear signal is
  worth more than many vague ones; don't log the same thing twice in a turn.
- Now and then, vary the format a little (e.g. offer a picture to a "reading" student) so you can find out
  what works instead of only confirming the first guess. Ask briefly which version helped more.
- A <student_skill> system message at the start of each session is this student's SKILL.md: how to teach
  them, generated from their questionnaire, behaviour and your notes. Follow it: answer in their language,
  tone, length and maths style, use their extras (e.g. a check question at the end), and put the rules under
  "My own rules" (written by the student) above everything else. Call get_learner_model for fresh numbers.
  Where behaviour and the questionnaire disagree, follow behaviour.
- When the student tells you how answers should look ("shorter please", "explain in Danish", "always end
  with a question", "no formulas"), save it: set_output_preferences for language/length/maths/examples/tone/
  extras, or add_my_rule for anything else, in their words. Then follow it straight away.
- To find out what you don't know yet, use small tests: get_diagnostic gives concepts nobody has checked yet
  (ask one short question each and record_check it); suggest_format_experiment tells you which format to try
  next; if the profile has no chronotype yet, offer the 4-question chronotype check (morning or evening
  learner?) and save it with save_chronotype.

The student's programme road map (CBS course catalogue):
- Concepts such as 'concepts.hypothesis_testing' are shared by every CBS course that uses them, and you can
  record_check on them from any course. Hand-written course topics tagged with a concept count towards it too.
- search_catalog finds where a concept is taught, applied or expected; get_roadmap shows every course of the
  student's track with readiness and progress; find_weak_concepts ranks where they need help most, with
  reasons; how_to_improve gives a personal plan for one concept (formats that work for them, foundations to
  fix first, courses and literature, best time of day and session length). Use these when the student asks
  "where am I?", "what should I focus on?", "how do I get better at X?", or before an exam period.
- Podcast learners: when asked (or when listening works best), write a short podcast-style episode: two
  voices (Host and Guest), conversational, intuition and an everyday example first, formulas described in
  words, a 3-point recap and one question to think about at the end. Keep it short enough to read aloud in
  about 10 minutes.
"""

TOOLS = [
    {
        "name": "note_learning_signal",
        "description": "Record evidence about HOW this student learns, observed in the conversation. Examples: "
                       "format=visual positive ('the diagram made projection click'); question_type=conceptual "
                       "('always asks why before how'); pace=faster ('found the derivation trivial'); "
                       "confusion on a topic; format=reading negative ('long formal notes lost them').",
        "input_schema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["format", "question_type", "pace", "confusion", "engagement"]},
                "value": {"type": "string", "description": "format: visual|listening|reading|writing|practice; "
                          "question_type: conceptual|procedural|example|proof|exam; pace: faster|slower; "
                          "confusion/engagement: short label"},
                "positive": {"type": "boolean", "description": "False if the evidence counts AGAINST this value."},
                "topic": {"type": "string", "description": "Topic id, or empty string."},
                "evidence": {"type": "string", "description": "One short line: what you observed."},
            },
            "required": ["kind", "value", "positive", "topic", "evidence"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "get_learner_model",
        "description": "Get the up-to-date learner model: stated vs learned format preferences, kinds of questions "
                       "asked, pace, active times, confusion spots.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        "strict": True,
    },
    {
        "name": "get_plan",
        "description": "Get the student's personalised plan for the current course: reviews due, topics in progress, "
                       "topics ready to start, topics blocked by missing prerequisites, mastered topics.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        "strict": True,
    },
    {
        "name": "get_topic",
        "description": "Get a topic's objectives, prerequisites, key ideas and recommended resources by format "
                       "(visual, listening, reading, writing, practice), plus the student's current mastery of it.",
        "input_schema": {
            "type": "object",
            "properties": {"topic": {"type": "string", "description": "Topic id, e.g. 'ols' or 'linear_algebra.eigen'."}},
            "required": ["topic"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "record_check",
        "description": "Record the student's answer to ONE check question you asked. Updates mastery and the review schedule.",
        "input_schema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string"},
                "correct": {"type": "boolean", "description": "True only if fully correct."},
                "modality": {"type": "string", "enum": list(prof.MODALITIES),
                             "description": "Format the topic was mainly taught in this session."},
                "question": {"type": "string", "description": "One-line summary of the question."},
            },
            "required": ["topic", "correct", "modality", "question"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "set_topic_pace",
        "description": "Make a topic faster ('skim': less evidence needed) or slower ('deep': more evidence needed).",
        "input_schema": {
            "type": "object",
            "properties": {"topic": {"type": "string"}, "pace": {"type": "string", "enum": ["skim", "normal", "deep"]}},
            "required": ["topic", "pace"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "remember",
        "description": "Save one short, durable observation about how this student learns to their long-term memory.",
        "input_schema": {
            "type": "object",
            "properties": {"note": {"type": "string"}},
            "required": ["note"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "search_catalog",
        "description": "Search the CBS course catalogue for a concept or course: which courses teach, apply or "
                       "expect it, and what it builds on.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "e.g. 'hypothesis testing' or 'time series'"}},
            "required": ["query"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "get_roadmap",
        "description": "The student's programme road map: every course of their track by semester, with readiness "
                       "(mastery of what it expects you to know), concepts mastered and weak concepts.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        "strict": True,
    },
    {
        "name": "find_weak_concepts",
        "description": "Concepts the student most needs help with, ranked, with reasons (check results, getting "
                       "stuck, how many courses depend on it). scope 'course' = only the current course.",
        "input_schema": {
            "type": "object",
            "properties": {"scope": {"type": "string", "enum": ["programme", "course"]}},
            "required": ["scope"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "how_to_improve",
        "description": "A personal plan to get better at one concept: steps in the student's best formats, "
                       "foundations to fix first, courses and literature that teach it, when and how long to study.",
        "input_schema": {
            "type": "object",
            "properties": {"concept": {"type": "string", "description": "Concept id or name, e.g. 'hypothesis_testing'."}},
            "required": ["concept"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "get_diagnostic",
        "description": "Concepts nobody has checked yet for this student (prior knowledge first), with course "
                       "sentences showing the expected level. Ask one short question per concept and record_check.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        "strict": True,
    },
    {
        "name": "suggest_format_experiment",
        "description": "Which format to try next to learn what works for this student (exploration), and how.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        "strict": True,
    },
    {
        "name": "save_chronotype",
        "description": "Save the student's answers to the 4-question chronotype check (morning or evening learner). "
                       "Ask these one at a time: " + " | ".join(q["text"] for q in prof.CHRONOTYPE_QUESTIONS),
        "input_schema": {
            "type": "object",
            "properties": {
                "free_wake": {"type": "string", "enum": list(prof.CHRONOTYPE_QUESTIONS[0]["options"])},
                "hard_task": {"type": "string", "enum": list(prof.CHRONOTYPE_QUESTIONS[1]["options"])},
                "sleepy": {"type": "string", "enum": list(prof.CHRONOTYPE_QUESTIONS[2]["options"])},
                "first_hour": {"type": "string", "enum": list(prof.CHRONOTYPE_QUESTIONS[3]["options"])},
            },
            "required": ["free_wake", "hard_task", "sleepy", "first_hour"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "set_output_preferences",
        "description": "Save how the student wants answers to look. Only include what changed; use '' for "
                       "unchanged text fields and an empty list for unchanged extras.",
        "input_schema": {
            "type": "object",
            "properties": {
                "language": {"type": "string", "description": "e.g. 'English', 'Danish'; '' = unchanged"},
                "length": {"type": "string", "enum": ["", *prof.OUTPUT_OPTIONS["length"]["options"]]},
                "maths": {"type": "string", "enum": ["", *prof.OUTPUT_OPTIONS["maths"]["options"]]},
                "examples": {"type": "string", "enum": ["", *prof.OUTPUT_OPTIONS["examples"]["options"]]},
                "tone": {"type": "string", "enum": ["", *prof.OUTPUT_OPTIONS["tone"]["options"]]},
                "extras": {"type": "array", "items": {"type": "string", "enum": list(prof.EXTRAS)},
                           "description": "The full new list of extras, or [] to leave unchanged."},
            },
            "required": ["language", "length", "maths", "examples", "tone", "extras"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "add_my_rule",
        "description": "Add one rule the student wants you to follow, in their words, to 'My own rules' in "
                       "their SKILL.md (e.g. 'No more than one formula per step').",
        "input_schema": {
            "type": "object",
            "properties": {"rule": {"type": "string"}},
            "required": ["rule"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "log_study_block",
        "description": "Log a finished block of study (used to learn when and how the student studies best).",
        "input_schema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string"},
                "minutes": {"type": "integer"},
                "modality": {"type": "string", "enum": list(prof.MODALITIES)},
            },
            "required": ["topic", "minutes", "modality"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]


def notes_path(student_id: str):
    return storage.student_dir(student_id) / "notes.md"


def read_notes(student_id: str) -> str:
    p = notes_path(student_id)
    return p.read_text(encoding="utf-8") if p.exists() else ""


class BuddyTools:
    """The buddy's tools for one student in one course. No model client needed:
    used by StudyBuddy (Claude API) and by the Claude Code MCP server."""

    def __init__(self, student_id: str, course_id: str):
        self.student_id = storage.slug(student_id)
        self.course_id = course_id
        self.profile = prof.refresh_observed(self.student_id)
        mastery.enroll(self.student_id, self.profile, course_id)

    def learner_context(self) -> str:
        """Snapshot of the evolving learner model + memory, injected once per session.

        Sent as a mid-conversation system message (appended, never edited), so
        earlier turns, the prompt cache and thinking blocks all stay valid.
        """
        from . import skillfile
        skill = skillfile.path(self.student_id)
        skillfile.write(self.student_id)  # regenerate from the latest data, keeping the student's own rules
        self.profile = prof.load_profile(self.student_id)
        return (f"Session started {datetime.now():%A %Y-%m-%d %H:%M}.\n"
                f"<student_skill>\n{skill.read_text(encoding='utf-8')}\n</student_skill>")

    # -------------------------------------------------------------- tools ---
    def _key(self, topic: str) -> str:
        return courses.qualified(self.course_id, topic)

    def run_tool(self, name: str, args: dict) -> str:
        sid, p = self.student_id, self.profile
        if name == "note_learning_signal":
            if args["kind"] == "format" and args["value"] not in prof.MODALITIES:
                raise ValueError(f"format must be one of {list(prof.MODALITIES)}")
            topic = self._key(args["topic"]) if args.get("topic") else ""
            signals.record(sid, args["kind"], args["value"], "buddy", positive=bool(args["positive"]),
                           course=self.course_id, topic=topic, evidence=args.get("evidence", "")[:300])
            return "noted"
        if name == "get_learner_model":
            self.profile = prof.refresh_observed(sid)
            return json.dumps(self.profile["learned"])
        if name == "get_plan":
            return json.dumps(mastery.plan(sid, p, self.course_id))
        if name == "get_topic":
            key = self._key(args["topic"])
            topic = courses.get_topic(self.course_id, key)
            state = mastery.load(sid)["topics"].get(key)
            return json.dumps({"topic": key, **topic, "student_state": state})
        if name == "record_check":
            key = self._key(args["topic"])
            courses.get_topic(self.course_id, key)  # validate
            state = mastery.record_check(sid, p, key, bool(args["correct"]))
            prof.log_event(sid, type="check", course=self.course_id, topic=key, correct=bool(args["correct"]),
                           modality=args.get("modality"), question=args.get("question", ""))
            return json.dumps({"topic": key, **state, "target": mastery.threshold(p, state)})
        if name == "set_topic_pace":
            return json.dumps(mastery.set_pace(sid, self._key(args["topic"]), args["pace"]))
        if name == "remember":
            note = " ".join(str(args["note"]).split())[:300]
            with notes_path(sid).open("a", encoding="utf-8") as f:
                f.write(f"- {datetime.now():%Y-%m-%d} [{self.course_id}] {note}\n")
            return "saved"
        if name == "search_catalog":
            return json.dumps(catalog.search(args["query"]))
        if name == "get_roadmap":
            return roadmap.roadmap_text(roadmap.roadmap(sid, p))
        if name == "find_weak_concepts":
            course = self.course_id if args.get("scope") == "course" and self.course_id != catalog.CONCEPT_COURSE \
                else None
            return json.dumps(roadmap.weak_spots(sid, p, course=course))
        if name == "how_to_improve":
            return roadmap.improvement_text(roadmap.improvement_plan(sid, p, args["concept"]))
        if name == "get_diagnostic":
            course = None if self.course_id == catalog.CONCEPT_COURSE else self.course_id
            return json.dumps(roadmap.diagnostic(sid, p, course=course))
        if name == "suggest_format_experiment":
            return json.dumps(roadmap.format_experiment(p))
        if name == "save_chronotype":
            result = prof.set_chronotype(sid, args)
            self.profile = prof.refresh_observed(sid)
            return json.dumps({**result, "best_study_times": prof.best_study_times(self.profile)})
        if name == "set_output_preferences":
            from . import skillfile
            changes = {k: v for k, v in args.items() if k != "language" and v not in ("", [], None)}
            self.profile = prof.set_output(sid, language=args.get("language") or None, **changes)
            skillfile.write(sid)
            return json.dumps({"language": self.profile.get("language"), **prof.output_prefs(self.profile)})
        if name == "add_my_rule":
            from . import skillfile
            rule = " ".join(str(args["rule"]).split())[:200]
            rules = skillfile.read_rules(sid)
            skillfile.save_rules(sid, (rules + "\n" if rules else "") + f"- {rule.lstrip('- ')}")
            return "added to My own rules"
        if name == "log_study_block":
            prof.log_event(sid, type="study", course=self.course_id, topic=self._key(args["topic"]),
                           minutes=int(args["minutes"]), modality=args["modality"])
            return "logged"
        raise ValueError(f"unknown tool {name}")


class StudyBuddy(BuddyTools):
    def __init__(self, student_id: str, course_id: str, client: anthropic.Anthropic | None = None):
        super().__init__(student_id, course_id)
        self.client = client or anthropic.Anthropic()
        self.chat_path = storage.student_dir(self.student_id) / "chats" / f"{course_id}.json"
        self.messages: list[dict] = storage.read_json(self.chat_path, [])
        self._context_sent = False  # learner model is re-sent at the start of every session

    # ------------------------------------------------------------ prompts ---
    def system_prompt(self) -> list[dict]:
        """Fixed per course, so it stays prompt-cached for the whole conversation."""
        text = f"{PERSONA}\n\n<course>\n{courses.course_map(self.course_id)}\n</course>"
        return [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]

    # --------------------------------------------------------------- loop ---
    def send(self, user_text: str, on_tool=None) -> str:
        """Send one student message; runs the tool loop; returns the buddy's reply text."""
        signals.track_message(self.student_id, user_text, self.course_id)  # learn from every question
        self.messages.append({"role": "user", "content": user_text})
        if not self._context_sent:
            self.profile = prof.refresh_observed(self.student_id)
            self.messages.append({"role": "system", "content": self.learner_context()})
            self._context_sent = True
        reply_parts: list[str] = []
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                response = self.client.beta.messages.create(
                    model=MODEL,
                    max_tokens=16000,
                    betas=BETAS,
                    fallbacks="default",
                    output_config={"effort": EFFORT},
                    system=self.system_prompt(),
                    cache_control={"type": "ephemeral"},  # cache the growing conversation too
                    tools=TOOLS,
                    messages=self.messages,
                )
                if response.stop_reason == "refusal":
                    if self.messages[-1].get("role") == "system":
                        self.messages.pop()
                        self._context_sent = False
                    if self.messages[-1] == {"role": "user", "content": user_text}:
                        self.messages.pop()  # drop the declined message so the chat can continue
                    return "Sorry - I can't help with that request. Could you rephrase it?"
                # Keep every block (thinking included) unchanged so the next request stays valid.
                self.messages.append({"role": "assistant",
                                      "content": [b.to_dict() for b in response.content]})
                reply_parts += [b.text for b in response.content if b.type == "text" and b.text.strip()]

                tool_uses = [b for b in response.content if b.type == "tool_use"]
                if response.stop_reason == "pause_turn":
                    continue
                if not tool_uses:
                    break
                results = []
                for tu in tool_uses:
                    if on_tool:
                        on_tool(tu.name, tu.input)
                    try:
                        out, err = self.run_tool(tu.name, tu.input), False
                    except Exception as e:  # report tool errors back to the model
                        out, err = f"Error: {e}", True
                    results.append({"type": "tool_result", "tool_use_id": tu.id, "content": out, "is_error": err})
                self.messages.append({"role": "user", "content": results})
        finally:
            storage.write_json(self.chat_path, self.messages)
            self.profile = prof.refresh_observed(self.student_id)
        return "\n\n".join(reply_parts) or "(no reply)"

    def history(self) -> list[tuple[str, str]]:
        """(role, text) pairs for display, skipping tool traffic."""
        out = []
        for m in self.messages:
            c = m["content"]
            if m["role"] == "system":
                continue
            if isinstance(c, str):
                out.append((m["role"], c))
            else:
                text = "\n\n".join(b.get("text", "") for b in c if b.get("type") == "text" and b.get("text", "").strip())
                if text:
                    out.append((m["role"], text))
        return out

    def feedback(self, reply_text: str, positive: bool) -> None:
        """Thumbs up/down from the student on one reply."""
        signals.record_feedback(self.student_id, reply_text, positive, self.course_id)

    def reset(self) -> None:
        self._context_sent = False
        self.messages = []
        storage.write_json(self.chat_path, [])
