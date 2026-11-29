"""SQLite storage: schema, connection helper and tiny query helpers.

One connection per request (WAL mode), foreign keys on. Datetimes are stored as local wall-clock ISO
strings ("2026-11-18T10:00") and dates as "2026-11-18": the app deals with one university timezone.
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Optional

DEFAULT_DB_PATH = os.environ.get("DATABASE_PATH", str(Path(__file__).resolve().parent.parent / "data" / "smart_life.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  lang TEXT NOT NULL DEFAULT 'ar',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions(
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_settings(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  day_start TEXT NOT NULL DEFAULT '08:00',
  day_end TEXT NOT NULL DEFAULT '23:00',
  max_focus_minutes INTEGER NOT NULL DEFAULT 360,
  notif_event_reminders INTEGER NOT NULL DEFAULT 1,
  notif_minutes_before INTEGER NOT NULL DEFAULT 30,
  notif_task_deadlines INTEGER NOT NULL DEFAULT 1,
  notif_risk_alerts INTEGER NOT NULL DEFAULT 1,
  notif_project_alerts INTEGER NOT NULL DEFAULT 1,
  share_availability_with_team INTEGER NOT NULL DEFAULT 1,
  share_level_with_team INTEGER NOT NULL DEFAULT 0,
  ai_llm_enabled INTEGER NOT NULL DEFAULT 0,
  perm_calendar INTEGER NOT NULL DEFAULT 1,
  perm_tasks INTEGER NOT NULL DEFAULT 1,
  perm_habits INTEGER NOT NULL DEFAULT 1,
  perm_projects INTEGER NOT NULL DEFAULT 1,
  perm_academic INTEGER NOT NULL DEFAULT 1
);

-- ---------------------------------------------------------------- regulation (structured data)
CREATE TABLE IF NOT EXISTS regulation_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS programs(
  code TEXT PRIMARY KEY, name TEXT NOT NULL, name_ar TEXT NOT NULL DEFAULT '',
  total_hours INTEGER NOT NULL, project1 TEXT NOT NULL, project2 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS courses(
  code TEXT PRIMARY KEY, name TEXT NOT NULL, credits INTEGER NOT NULL,
  source TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS prerequisites(
  course_code TEXT NOT NULL REFERENCES courses(code),
  prereq_code TEXT NOT NULL REFERENCES courses(code),
  PRIMARY KEY(course_code, prereq_code),
  CHECK(course_code <> prereq_code)
);
CREATE TABLE IF NOT EXISTS plan_slots(
  id INTEGER PRIMARY KEY,
  program_code TEXT NOT NULL REFERENCES programs(code),
  level INTEGER NOT NULL, semester INTEGER NOT NULL, position INTEGER NOT NULL,
  course_code TEXT REFERENCES courses(code), pool TEXT, label TEXT NOT NULL DEFAULT '', credits INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS elective_pool_courses(
  program_code TEXT NOT NULL REFERENCES programs(code),
  pool TEXT NOT NULL, course_code TEXT NOT NULL REFERENCES courses(code),
  PRIMARY KEY(program_code, pool, course_code)
);

-- ---------------------------------------------------------------- student academic data
CREATE TABLE IF NOT EXISTS academic_profiles(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  program_code TEXT, university_id TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS student_courses(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  course_code TEXT NOT NULL,
  term_year INTEGER NOT NULL, term_season INTEGER NOT NULL,
  status TEXT NOT NULL, letter TEXT, grade_points REAL,
  UNIQUE(user_id, course_code, term_year, term_season),
  CHECK(grade_points IS NULL OR (grade_points >= 0 AND grade_points <= 4))
);
CREATE TABLE IF NOT EXISTS wishlist_courses(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  course_code TEXT NOT NULL, PRIMARY KEY(user_id, course_code)
);

-- ---------------------------------------------------------------- calendar, tasks, habits
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, title TEXT NOT NULL, course_code TEXT,
  start_at TEXT NOT NULL, end_at TEXT NOT NULL,
  repeat TEXT NOT NULL DEFAULT 'none', repeat_until TEXT,
  location TEXT, notes TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_events_user ON events(user_id, start_at);
CREATE TABLE IF NOT EXISTS event_exceptions(
  event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
  date TEXT NOT NULL, PRIMARY KEY(event_id, date)
);
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title TEXT NOT NULL, notes TEXT, priority INTEGER NOT NULL DEFAULT 2,
  due_at TEXT, est_minutes INTEGER NOT NULL DEFAULT 60, actual_minutes INTEGER,
  status TEXT NOT NULL DEFAULT 'todo', course_code TEXT,
  started_at TEXT, completed_at TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_tasks_user ON tasks(user_id, status, due_at);
CREATE TABLE IF NOT EXISTS scheduled_blocks(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  date TEXT NOT NULL, start_at TEXT NOT NULL, end_at TEXT NOT NULL,
  kind TEXT NOT NULL, ref_type TEXT, ref_id INTEGER, title TEXT NOT NULL,
  done INTEGER NOT NULL DEFAULT 0, auto INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_blocks_user ON scheduled_blocks(user_id, date);
CREATE TABLE IF NOT EXISTS habits(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL, category TEXT NOT NULL DEFAULT 'personal',
  days TEXT NOT NULL DEFAULT '1,2,3,4,5,6,7', preferred_time TEXT, duration_min INTEGER NOT NULL DEFAULT 30,
  active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS habit_logs(
  habit_id INTEGER NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
  date TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 1, actual_minutes INTEGER,
  PRIMARY KEY(habit_id, date)
);

-- ---------------------------------------------------------------- team projects
CREATE TABLE IF NOT EXISTS projects(
  id INTEGER PRIMARY KEY,
  owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL, description TEXT, requirements TEXT, deadline TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS project_members(
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role TEXT NOT NULL DEFAULT 'member', skills TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(project_id, user_id)
);
CREATE TABLE IF NOT EXISTS project_invites(
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  email TEXT NOT NULL, skills TEXT NOT NULL DEFAULT '', PRIMARY KEY(project_id, email)
);
CREATE TABLE IF NOT EXISTS project_tasks(
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  title TEXT NOT NULL, phase TEXT NOT NULL DEFAULT '', assignee_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  priority INTEGER NOT NULL DEFAULT 2, due_at TEXT, est_minutes INTEGER NOT NULL DEFAULT 120,
  actual_minutes INTEGER, status TEXT NOT NULL DEFAULT 'not_started',
  depends_on TEXT NOT NULL DEFAULT '[]', skills TEXT NOT NULL DEFAULT '',
  started_at TEXT, completed_at TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ptasks ON project_tasks(project_id, status);
CREATE TABLE IF NOT EXISTS reallocation_proposals(
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  round INTEGER NOT NULL DEFAULT 1, parent_id INTEGER,
  status TEXT NOT NULL DEFAULT 'pending',
  changes TEXT NOT NULL, rationale TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reallocation_votes(
  proposal_id INTEGER NOT NULL REFERENCES reallocation_proposals(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  approve INTEGER NOT NULL, reason TEXT, PRIMARY KEY(proposal_id, user_id)
);

-- ---------------------------------------------------------------- notifications, AI, audit
CREATE TABLE IF NOT EXISTS notifications(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, payload TEXT NOT NULL, link TEXT,
  remind_at TEXT, read INTEGER NOT NULL DEFAULT 0, dedupe_key TEXT NOT NULL, created_at TEXT NOT NULL,
  UNIQUE(user_id, dedupe_key)
);
CREATE TABLE IF NOT EXISTS ai_messages(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role TEXT NOT NULL, content TEXT NOT NULL, data TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_proposals(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  intent TEXT NOT NULL, agent TEXT NOT NULL, title TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '',
  actions TEXT NOT NULL, options TEXT, destructive INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'pending', trace TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL, resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY,
  user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  action TEXT NOT NULL, entity TEXT NOT NULL, entity_id INTEGER, detail TEXT,
  via TEXT NOT NULL DEFAULT 'user', created_at TEXT NOT NULL
);
"""


def connect(path: Optional[str] = None) -> sqlite3.Connection:
    path = path or DEFAULT_DB_PATH
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db(path: Optional[str] = None) -> None:
    conn = connect(path)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


# ------------------------------------------------------------------ helpers
def q(conn: sqlite3.Connection, sql: str, args: Iterable[Any] = ()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, tuple(args)).fetchall()]


def q1(conn: sqlite3.Connection, sql: str, args: Iterable[Any] = ()) -> Optional[dict]:
    r = conn.execute(sql, tuple(args)).fetchone()
    return dict(r) if r else None


def ex(conn: sqlite3.Connection, sql: str, args: Iterable[Any] = ()) -> int:
    return conn.execute(sql, tuple(args)).lastrowid or 0


def jdump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def jload(text: Optional[str], default: Any = None) -> Any:
    if not text:
        return default
    try:
        return json.loads(text)
    except ValueError:
        return default
