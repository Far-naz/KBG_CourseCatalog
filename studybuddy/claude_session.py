"""Which student/course is being studied in which Claude Code session.

Shared between the MCP server (which starts/ends study sessions) and the
UserPromptSubmit hook (which learns from every question the student types).
Stored in data/.claude_session.json.

Binding: when the student types `/study ...`, the hook records that Claude Code
session's id. `start_session` then fills in student and course. From then on
the hook only tracks prompts from that same Claude Code session, so ordinary
coding sessions in this repository are never logged.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime

from . import storage

STUDY_COMMAND = re.compile(r"^\s*/study\b", re.IGNORECASE)


def _path():
    return storage.DATA_DIR / ".claude_session.json"


def load() -> dict:
    return storage.read_json(_path(), {})


def save(state: dict) -> None:
    storage.write_json(_path(), state)


def start(student_id: str, course_id: str) -> dict:
    state = load()
    state.update(student=student_id, course=course_id, started=datetime.now().isoformat(timespec="seconds"))
    save(state)
    return state


def end() -> None:
    if _path().exists():
        _path().unlink()


def on_prompt(event: dict) -> str | None:
    """Handle one UserPromptSubmit event. Returns what was done (for tests)."""
    from . import signals

    prompt, session_id = event.get("prompt", ""), event.get("session_id")
    if STUDY_COMMAND.match(prompt):
        save({"session_id": session_id, "bound": datetime.now().isoformat(timespec="seconds")})
        return "bound"
    state = load()
    if not (state.get("student") and state.get("course")):
        return None
    if state.get("session_id") is None:  # session started without /study: bind to the first prompt seen
        state["session_id"] = session_id
        save(state)
    if state["session_id"] != session_id:
        return None
    signals.track_message(state["student"], prompt, state["course"])
    return "tracked"


def hook_main() -> None:
    """Entry point for the Claude Code hook. Never blocks the prompt."""
    try:
        on_prompt(json.load(sys.stdin))
    except Exception as e:  # a tracking failure must never get in the student's way
        print(f"studybuddy hook: {e}", file=sys.stderr)
    sys.exit(0)


if __name__ == "__main__":
    hook_main()
