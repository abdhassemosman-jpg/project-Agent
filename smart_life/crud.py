"""Validated create/update/delete for the user's own data. Used by the REST routes and by the approved
AI actions, so both paths share the same rules and both write to the audit log."""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timedelta
from typing import Any, Optional

from .calendar_svc import EVENT_KINDS
from .db import ex, jdump, q, q1
from .timeutil import fmt_date, fmt_dt, parse_date, parse_dt

HABIT_CATEGORIES = ("personal", "exercise", "reading", "study", "sleep", "health")
TASK_STATUSES = ("todo", "doing", "done")
_HM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class CrudError(Exception):
    def __init__(self, code: str, status: int = 400, field: Optional[str] = None):
        super().__init__(code)
        self.code, self.status, self.field = code, status, field


def audit(conn, user_id: int, action: str, entity: str, entity_id: Optional[int], detail: dict, now: datetime, via: str = "user") -> None:
    ex(conn, "INSERT INTO audit_log(user_id,action,entity,entity_id,detail,via,created_at) VALUES (?,?,?,?,?,?,?)",
       (user_id, action, entity, entity_id, jdump(detail), via, fmt_dt(now)))


def _dt(value: Any, field: str, required: bool = False) -> Optional[str]:
    if value in (None, ""):
        if required:
            raise CrudError("REQUIRED", 400, field)
        return None
    try:
        return fmt_dt(parse_dt(str(value)))
    except Exception:
        raise CrudError("BAD_DATETIME", 400, field) from None


def _int(value: Any, field: str, lo: int, hi: int, default: Optional[int] = None) -> int:
    if value in (None, ""):
        if default is None:
            raise CrudError("REQUIRED", 400, field)
        return default
    try:
        v = int(value)
    except (TypeError, ValueError):
        raise CrudError("BAD_NUMBER", 400, field) from None
    if not lo <= v <= hi:
        raise CrudError("OUT_OF_RANGE", 400, field)
    return v


def _title(value: Any) -> str:
    t = (value or "").strip() if isinstance(value, str) else ""
    if not t:
        raise CrudError("REQUIRED", 400, "title")
    if len(t) > 200:
        raise CrudError("TOO_LONG", 400, "title")
    return t


def _owned(conn, table: str, row_id: int, user_id: int) -> dict:
    assert table in ("tasks", "events", "habits", "scheduled_blocks")
    row = q1(conn, f"SELECT * FROM {table} WHERE id=? AND user_id=?", (row_id, user_id))
    if row is None:
        raise CrudError("NOT_FOUND", 404)
    return row


# ---------------------------------------------------------------------------------- tasks
def create_task(conn, user_id: int, d: dict, now: datetime, via: str = "user") -> dict:
    due = _dt(d.get("due_at"), "due_at")
    tid = ex(conn, "INSERT INTO tasks(user_id,title,notes,priority,due_at,est_minutes,status,course_code,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
             (user_id, _title(d.get("title")), (d.get("notes") or "")[:2000], _int(d.get("priority"), "priority", 1, 3, 2), due,
              _int(d.get("est_minutes"), "est_minutes", 5, 1440, 60), "todo", (d.get("course_code") or None), fmt_dt(now)))
    audit(conn, user_id, "create", "task", tid, {"title": d.get("title")}, now, via)
    return _owned(conn, "tasks", tid, user_id)


def update_task(conn, user_id: int, task_id: int, d: dict, now: datetime, via: str = "user") -> dict:
    cur = _owned(conn, "tasks", task_id, user_id)
    new = {
        "title": _title(d["title"]) if "title" in d else cur["title"],
        "notes": (d.get("notes") or "")[:2000] if "notes" in d else cur["notes"],
        "priority": _int(d.get("priority"), "priority", 1, 3) if "priority" in d else cur["priority"],
        "due_at": _dt(d.get("due_at"), "due_at") if "due_at" in d else cur["due_at"],
        "est_minutes": _int(d.get("est_minutes"), "est_minutes", 5, 1440) if "est_minutes" in d else cur["est_minutes"],
        "course_code": (d.get("course_code") or None) if "course_code" in d else cur["course_code"],
    }
    ex(conn, "UPDATE tasks SET title=?,notes=?,priority=?,due_at=?,est_minutes=?,course_code=? WHERE id=?",
       (new["title"], new["notes"], new["priority"], new["due_at"], new["est_minutes"], new["course_code"], task_id))
    audit(conn, user_id, "update", "task", task_id, {"before": {k: cur[k] for k in new}, "after": new}, now, via)
    return _owned(conn, "tasks", task_id, user_id)


def delete_task(conn, user_id: int, task_id: int, now: datetime, via: str = "user") -> None:
    cur = _owned(conn, "tasks", task_id, user_id)
    ex(conn, "DELETE FROM scheduled_blocks WHERE user_id=? AND ref_type='task' AND ref_id=?", (user_id, task_id))
    ex(conn, "DELETE FROM tasks WHERE id=?", (task_id,))
    audit(conn, user_id, "delete", "task", task_id, {"title": cur["title"]}, now, via)


def set_task_status(conn, user_id: int, task_id: int, status: str, now: datetime, actual_minutes: Optional[int] = None) -> dict:
    if status not in TASK_STATUSES:
        raise CrudError("INVALID_STATUS", 400, "status")
    cur = _owned(conn, "tasks", task_id, user_id)
    started = cur["started_at"] or (fmt_dt(now) if status in ("doing", "done") else None)
    completed = fmt_dt(now) if status == "done" else None
    actual = cur["actual_minutes"]
    if status == "done":
        if actual_minutes is not None:
            actual = _int(actual_minutes, "actual_minutes", 1, 1440)
        else:  # fall back to the focus blocks the student ticked off
            mins = sum(int((parse_dt(b["end_at"]) - parse_dt(b["start_at"])).total_seconds() // 60)
                       for b in q(conn, "SELECT start_at,end_at FROM scheduled_blocks WHERE user_id=? AND ref_type='task' AND ref_id=? AND done=1", (user_id, task_id)))
            actual = mins or actual
        ex(conn, "DELETE FROM scheduled_blocks WHERE user_id=? AND ref_type='task' AND ref_id=? AND done=0 AND start_at>=?", (user_id, task_id, fmt_dt(now)))
    elif status == "todo":
        started, actual = None, None
    ex(conn, "UPDATE tasks SET status=?,started_at=?,completed_at=?,actual_minutes=? WHERE id=?", (status, started, completed, actual, task_id))
    audit(conn, user_id, "status", "task", task_id, {"from": cur["status"], "to": status, "actual_minutes": actual}, now)
    return _owned(conn, "tasks", task_id, user_id)


# ---------------------------------------------------------------------------------- events
def _event_fields(d: dict, cur: Optional[dict] = None) -> dict:
    g = lambda k: d[k] if k in d else (cur[k] if cur else None)  # noqa: E731
    kind = g("kind") or "other"
    if kind not in EVENT_KINDS:
        raise CrudError("INVALID_KIND", 400, "kind")
    start, end = _dt(g("start_at"), "start_at", True), _dt(g("end_at"), "end_at", True)
    if parse_dt(end) <= parse_dt(start):  # type: ignore[arg-type]
        raise CrudError("END_BEFORE_START", 400, "end_at")
    repeat = g("repeat") or "none"
    if repeat not in ("none", "weekly"):
        raise CrudError("INVALID_REPEAT", 400, "repeat")
    until = g("repeat_until")
    if until:
        try:
            until = fmt_date(parse_date(str(until)[:10]))
        except Exception:
            raise CrudError("BAD_DATE", 400, "repeat_until") from None
    return {"kind": kind, "title": _title(g("title")), "course_code": g("course_code") or None, "start_at": start, "end_at": end,
            "repeat": repeat, "repeat_until": until or None, "location": (g("location") or "")[:200] or None, "notes": (g("notes") or "")[:2000] or None}


def create_event(conn, user_id: int, d: dict, now: datetime, via: str = "user") -> dict:
    f = _event_fields(d)
    eid = ex(conn, "INSERT INTO events(user_id,kind,title,course_code,start_at,end_at,repeat,repeat_until,location,notes,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
             (user_id, f["kind"], f["title"], f["course_code"], f["start_at"], f["end_at"], f["repeat"], f["repeat_until"], f["location"], f["notes"], fmt_dt(now)))
    audit(conn, user_id, "create", "event", eid, {"title": f["title"], "kind": f["kind"], "start_at": f["start_at"]}, now, via)
    return _owned(conn, "events", eid, user_id)


def update_event(conn, user_id: int, event_id: int, d: dict, now: datetime, via: str = "user") -> dict:
    cur = _owned(conn, "events", event_id, user_id)
    f = _event_fields(d, cur)
    ex(conn, "UPDATE events SET kind=?,title=?,course_code=?,start_at=?,end_at=?,repeat=?,repeat_until=?,location=?,notes=? WHERE id=?",
       (f["kind"], f["title"], f["course_code"], f["start_at"], f["end_at"], f["repeat"], f["repeat_until"], f["location"], f["notes"], event_id))
    audit(conn, user_id, "update", "event", event_id, {"before": {k: cur[k] for k in f}, "after": f}, now, via)
    return _owned(conn, "events", event_id, user_id)


def delete_event(conn, user_id: int, event_id: int, now: datetime, via: str = "user") -> None:
    cur = _owned(conn, "events", event_id, user_id)
    ex(conn, "DELETE FROM events WHERE id=?", (event_id,))
    audit(conn, user_id, "delete", "event", event_id, {"title": cur["title"]}, now, via)


def cancel_occurrence(conn, user_id: int, event_id: int, day: str, now: datetime, via: str = "user") -> None:
    cur = _owned(conn, "events", event_id, user_id)
    try:
        day = fmt_date(parse_date(day))
    except Exception:
        raise CrudError("BAD_DATE", 400, "date") from None
    if cur["repeat"] == "none":
        if cur["start_at"][:10] != day:
            raise CrudError("NO_SUCH_OCCURRENCE", 404)
    ex(conn, "INSERT OR IGNORE INTO event_exceptions(event_id,date) VALUES (?,?)", (event_id, day))
    audit(conn, user_id, "cancel_occurrence", "event", event_id, {"date": day, "title": cur["title"]}, now, via)


def restore_occurrence(conn, user_id: int, event_id: int, day: str, now: datetime) -> None:
    _owned(conn, "events", event_id, user_id)
    ex(conn, "DELETE FROM event_exceptions WHERE event_id=? AND date=?", (event_id, day))
    audit(conn, user_id, "restore_occurrence", "event", event_id, {"date": day}, now)


# ---------------------------------------------------------------------------------- habits
def _habit_fields(d: dict, cur: Optional[dict] = None) -> dict:
    g = lambda k, default=None: d[k] if k in d else (cur[k] if cur else default)  # noqa: E731
    cat = g("category", "personal") or "personal"
    if cat not in HABIT_CATEGORIES:
        raise CrudError("INVALID_CATEGORY", 400, "category")
    days = g("days", "1,2,3,4,5,6,7")
    if isinstance(days, list):
        days = ",".join(str(x) for x in days)
    nums = sorted({int(x) for x in str(days).split(",") if x.strip().isdigit()})
    if not nums or any(n < 1 or n > 7 for n in nums):
        raise CrudError("INVALID_DAYS", 400, "days")
    pt = g("preferred_time")
    if pt and not _HM.match(pt):
        raise CrudError("BAD_TIME", 400, "preferred_time")
    return {"name": _title(g("name")), "category": cat, "days": ",".join(map(str, nums)), "preferred_time": pt or None,
            "duration_min": _int(g("duration_min"), "duration_min", 5, 720, 30), "active": int(bool(g("active", 1)))}


def create_habit(conn, user_id: int, d: dict, now: datetime, via: str = "user") -> dict:
    f = _habit_fields(d)
    hid = ex(conn, "INSERT INTO habits(user_id,name,category,days,preferred_time,duration_min,active,created_at) VALUES (?,?,?,?,?,?,?,?)",
             (user_id, f["name"], f["category"], f["days"], f["preferred_time"], f["duration_min"], f["active"], fmt_dt(now)))
    audit(conn, user_id, "create", "habit", hid, {"name": f["name"]}, now, via)
    return _owned(conn, "habits", hid, user_id)


def update_habit(conn, user_id: int, habit_id: int, d: dict, now: datetime, via: str = "user") -> dict:
    cur = _owned(conn, "habits", habit_id, user_id)
    f = _habit_fields(d, cur)
    ex(conn, "UPDATE habits SET name=?,category=?,days=?,preferred_time=?,duration_min=?,active=? WHERE id=?",
       (f["name"], f["category"], f["days"], f["preferred_time"], f["duration_min"], f["active"], habit_id))
    audit(conn, user_id, "update", "habit", habit_id, {"before": {k: cur[k] for k in f}, "after": f}, now, via)
    return _owned(conn, "habits", habit_id, user_id)


def delete_habit(conn, user_id: int, habit_id: int, now: datetime, via: str = "user") -> None:
    cur = _owned(conn, "habits", habit_id, user_id)
    ex(conn, "DELETE FROM habits WHERE id=?", (habit_id,))
    audit(conn, user_id, "delete", "habit", habit_id, {"name": cur["name"]}, now, via)


def log_habit(conn, user_id: int, habit_id: int, day: str, done: bool, actual_minutes: Optional[int], now: datetime) -> None:
    _owned(conn, "habits", habit_id, user_id)
    day = fmt_date(parse_date(day))
    ex(conn, "INSERT INTO habit_logs(habit_id,date,done,actual_minutes) VALUES (?,?,?,?) "
             "ON CONFLICT(habit_id,date) DO UPDATE SET done=excluded.done, actual_minutes=excluded.actual_minutes",
       (habit_id, day, int(done), actual_minutes))


# ---------------------------------------------------------------------------------- plan blocks
def apply_plan(conn, user_id: int, start: str, days: int, blocks: list[dict], now: datetime, via: str = "user") -> int:
    """Replace the automatic, not-yet-done blocks of [start, start+days) with an approved plan."""
    d0 = parse_date(start)
    lo, hi = fmt_date(d0), fmt_date(d0 + timedelta(days=days))
    ex(conn, "DELETE FROM scheduled_blocks WHERE user_id=? AND auto=1 AND done=0 AND date>=? AND date<?", (user_id, lo, hi))
    n = 0
    for b in blocks:
        if not (lo <= b["date"] < hi):
            continue
        if b.get("ref_type") == "task" and q1(conn, "SELECT 1 FROM tasks WHERE id=? AND user_id=?", (b["ref_id"], user_id)) is None:
            continue
        ex(conn, "INSERT INTO scheduled_blocks(user_id,date,start_at,end_at,kind,ref_type,ref_id,title,done,auto,created_at) VALUES (?,?,?,?,?,?,?,?,0,1,?)",
           (user_id, b["date"], b["start_at"], b["end_at"], b["kind"], b.get("ref_type"), b.get("ref_id"), b["title"][:200], fmt_dt(now)))
        n += 1
    audit(conn, user_id, "apply_plan", "plan", None, {"start": lo, "days": days, "blocks": n}, now, via)
    return n


def toggle_block(conn, user_id: int, block_id: int, done: bool, now: datetime) -> dict:
    _owned(conn, "scheduled_blocks", block_id, user_id)
    ex(conn, "UPDATE scheduled_blocks SET done=? WHERE id=?", (int(done), block_id))
    return _owned(conn, "scheduled_blocks", block_id, user_id)


def wipe_user_data(conn, user_id: int) -> None:
    """Delete the account and everything that hangs off it (foreign keys cascade)."""
    owned = [r["id"] for r in q(conn, "SELECT id FROM projects WHERE owner_id=?", (user_id,))]
    for pid in owned:  # keep other members' projects alive by handing them over, otherwise drop the project
        heir = q1(conn, "SELECT user_id FROM project_members WHERE project_id=? AND user_id!=? ORDER BY user_id LIMIT 1", (pid, user_id))
        if heir:
            ex(conn, "UPDATE projects SET owner_id=? WHERE id=?", (heir["user_id"], pid))
            ex(conn, "UPDATE project_members SET role='owner' WHERE project_id=? AND user_id=?", (pid, heir["user_id"]))
    ex(conn, "DELETE FROM users WHERE id=?", (user_id,))
