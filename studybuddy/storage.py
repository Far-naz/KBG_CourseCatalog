"""Plain-file storage: one folder per student, human-readable JSON/Markdown.

data/students/<student_id>/
    profile.json    learner profile (questionnaire + observed behaviour)
    progress.json   per-course, per-topic mastery state
    sessions.jsonl  activity log (one study event per line)
    notes.md        the buddy's long-term memory about this student
    chats/<course>.json  saved conversation with the buddy for each course
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

ROOT = Path(os.environ.get("STUDYBUDDY_HOME", Path(__file__).resolve().parent.parent))
DATA_DIR = ROOT / "data" / "students"
COURSES_DIR = ROOT / "courses"


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_")
    if not s:
        raise ValueError("name must contain letters or digits")
    return s


def student_dir(student_id: str) -> Path:
    d = DATA_DIR / slug(student_id)
    (d / "chats").mkdir(parents=True, exist_ok=True)
    return d


def list_students() -> list[str]:
    if not DATA_DIR.exists():
        return []
    return sorted(p.name for p in DATA_DIR.iterdir() if (p / "profile.json").exists())


def read_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(path)


def append_jsonl(path: Path, record: dict) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
