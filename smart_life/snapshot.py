"""Load everything the planning services need about one user into plain dicts (one place to query)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from .db import jload, q, q1
from .timeutil import fmt_date, fmt_dt, parse_dt

PROJECT_STATUS_TO_TASK = {"not_started": "todo", "in_progress": "doing", "needs_review": "done", "done": "done"}

SETTINGS_DEFAULTS = {
    "day_start": "08:00", "day_end": "23:00", "max_focus_minutes": 360,
    "notif_event_reminders": 1, "notif_minutes_before": 30, "notif_task_deadlines": 1,
    "notif_risk_alerts": 1, "notif_project_alerts": 1,
    "share_availability_with_team": 1, "share_level_with_team": 0, "ai_llm_enabled": 0,
    "perm_calendar": 1, "perm_tasks": 1, "perm_habits": 1, "perm_projects": 1, "perm_academic": 1,
}


def load_settings(conn: sqlite3.Connection, user_id: int) -> dict:
    row = q1(conn, "SELECT * FROM user_settings WHERE user_id=?", (user_id,))
    if row is None:
        conn.execute("INSERT INTO user_settings(user_id) VALUES (?)", (user_id,))
        row = q1(conn, "SELECT * FROM user_settings WHERE user_id=?", (user_id,))
    return row  # type: ignore[return-value]


def work_items(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Personal tasks plus project tasks assigned to the user, in one shape."""
    items = []
    for t in q(conn, "SELECT * FROM tasks WHERE user_id=?", (user_id,)):
        items.append({
            "key": f"t{t['id']}", "ref_type": "task", "ref_id": t["id"], "title": t["title"],
            "due_at": t["due_at"], "due": parse_dt(t["due_at"]) if t["due_at"] else None,
            "est": t["est_minutes"], "priority": t["priority"], "status": t["status"],
            "raw_status": t["status"], "course_code": t["course_code"], "project_id": None, "project_name": None,
            "actual_minutes": t["actual_minutes"], "started_at": t["started_at"], "completed_at": t["completed_at"],
        })
    for t in q(conn, "SELECT pt.*, p.name AS project_name FROM project_tasks pt JOIN projects p ON p.id=pt.project_id "
                     "WHERE pt.assignee_id=?", (user_id,)):
        items.append({
            "key": f"p{t['id']}", "ref_type": "project_task", "ref_id": t["id"], "title": t["title"],
            "due_at": t["due_at"], "due": parse_dt(t["due_at"]) if t["due_at"] else None,
            "est": t["est_minutes"], "priority": t["priority"], "status": PROJECT_STATUS_TO_TASK[t["status"]],
            "raw_status": t["status"], "course_code": None, "project_id": t["project_id"], "project_name": t["project_name"],
            "actual_minutes": t["actual_minutes"], "started_at": t["started_at"], "completed_at": t["completed_at"],
        })
    return items


@dataclass
class Snapshot:
    user_id: int
    now: datetime
    settings: dict
    events: list[dict]
    exceptions: dict[int, set[str]]
    items: list[dict]
    habits: list[dict]
    habit_logs: list[dict]
    blocks: list[dict]
    done_items: list[dict] = field(default_factory=list)  # finished items with a measured duration

    def done_block_minutes(self) -> dict[tuple[str, int], int]:
        out: dict[tuple[str, int], int] = {}
        for b in self.blocks:
            if b["done"] and b["ref_type"] and b["ref_id"] is not None:
                minutes = int((parse_dt(b["end_at"]) - parse_dt(b["start_at"])).total_seconds() // 60)
                out[(b["ref_type"], b["ref_id"])] = out.get((b["ref_type"], b["ref_id"]), 0) + minutes
        return out


def load_snapshot(conn: sqlite3.Connection, user_id: int, now: datetime, past_days: int = 30) -> Snapshot:
    events = q(conn, "SELECT * FROM events WHERE user_id=?", (user_id,))
    exceptions: dict[int, set[str]] = {}
    for r in q(conn, "SELECT e.event_id, e.date FROM event_exceptions e JOIN events v ON v.id=e.event_id WHERE v.user_id=?", (user_id,)):
        exceptions.setdefault(r["event_id"], set()).add(r["date"])
    items = work_items(conn, user_id)
    since = fmt_date((now - timedelta(days=past_days)).date())
    habits = q(conn, "SELECT * FROM habits WHERE user_id=?", (user_id,))
    logs = q(conn, "SELECT l.* FROM habit_logs l JOIN habits h ON h.id=l.habit_id WHERE h.user_id=? AND l.date>=?", (user_id, since))
    blocks = q(conn, "SELECT * FROM scheduled_blocks WHERE user_id=? AND date>=?", (user_id, since))
    done = [i for i in items if i["status"] == "done" and (i["actual_minutes"] or 0) > 0 and i["est"] > 0]
    return Snapshot(user_id, now, load_settings(conn, user_id), events, exceptions, items, habits, logs, blocks, done)
