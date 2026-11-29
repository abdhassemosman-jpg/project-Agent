"""Applies an *accepted* proposal. The only place where agent output becomes a change.

Every action is checked against the same validators as the manual UI, against the student's agent
permission switches, and written to the audit log with via='agent'.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from .. import crud, team_db
from ..db import jdump, jload, q1
from ..snapshot import load_settings
from ..team import required_voters  # noqa: F401
from ..timeutil import fmt_dt
from .core import SCOPE_SETTING

ACTION_SCOPE = {
    "task.create": "tasks", "task.update": "tasks", "task.delete": "tasks",
    "event.create": "calendar", "event.update": "calendar", "event.delete": "calendar", "event.cancel_occurrence": "calendar",
    "habit.create": "habits", "habit.update": "habits", "habit.delete": "habits",
    "plan.apply": "tasks",
    "project.split_apply": "projects", "project.allocate": "projects", "project.rebalance": "projects",
    "wishlist.set": "academic",
}
DESTRUCTIVE = {"task.delete", "event.delete", "habit.delete", "event.cancel_occurrence"}


class ActionError(Exception):
    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.code, self.status = code, status


def execute(conn: sqlite3.Connection, user: dict, actions: list[dict], now: datetime) -> list[dict]:
    """Run actions in order inside the caller's transaction; the caller rolls back on any error."""
    uid = user["id"]
    settings = load_settings(conn, uid)
    created: dict[int, int] = {}
    results = []
    for i, a in enumerate(actions):
        typ, args = a["type"], dict(a.get("args", {}))
        scope = ACTION_SCOPE.get(typ)
        if scope is None:
            raise ActionError("ACTION_NOT_ALLOWED", 403)
        if not settings.get(SCOPE_SETTING[scope], 1):
            raise ActionError("PERMISSION_OFF", 403)
        out: Any = None
        if typ == "task.create":
            out = crud.create_task(conn, uid, args, now, "agent")["id"]
            created[i] = out
        elif typ == "task.update":
            out = crud.update_task(conn, uid, int(args.pop("id")), args, now, "agent")["id"]
        elif typ == "task.delete":
            crud.delete_task(conn, uid, int(args["id"]), now, "agent")
        elif typ == "event.create":
            out = crud.create_event(conn, uid, args, now, "agent")["id"]
            created[i] = out
        elif typ == "event.update":
            out = crud.update_event(conn, uid, int(args.pop("id")), args, now, "agent")["id"]
        elif typ == "event.delete":
            crud.delete_event(conn, uid, int(args["id"]), now, "agent")
        elif typ == "event.cancel_occurrence":
            crud.cancel_occurrence(conn, uid, int(args["event_id"]), args["date"], now, "agent")
        elif typ == "habit.create":
            out = crud.create_habit(conn, uid, args, now, "agent")["id"]
            created[i] = out
        elif typ == "habit.update":
            out = crud.update_habit(conn, uid, int(args.pop("id")), args, now, "agent")["id"]
        elif typ == "habit.delete":
            crud.delete_habit(conn, uid, int(args["id"]), now, "agent")
        elif typ == "plan.apply":
            remap = {int(k): created[int(v)] for k, v in (args.get("remap") or {}).items() if int(v) in created}
            blocks = []
            for b in args["blocks"]:
                b = dict(b)
                if b.get("ref_id") in remap:
                    b["ref_id"] = remap[b["ref_id"]]
                if isinstance(b.get("ref_id"), int) and b["ref_id"] < 0:
                    continue  # placeholder that was never created
                blocks.append(b)
            out = crud.apply_plan(conn, uid, args["start"], int(args["days"]), blocks, now, "agent")
        elif typ == "project.split_apply":
            team_db.require_owner(conn, int(args["project_id"]), uid)
            out = len(team_db.insert_split(conn, int(args["project_id"]), args["split"], now))
            team_db.audit(conn, uid, "split_apply", "project", int(args["project_id"]), {"tasks": out}, now, "agent")
        elif typ in ("project.allocate", "project.rebalance"):
            team_db.require_member(conn, int(args["project_id"]), uid)
            prop = team_db.create_proposal(conn, int(args["project_id"]), uid, args["changes"], args.get("rationale", {}), now)
            out = prop["id"]
        elif typ == "wishlist.set":
            from ..academic_svc import AcademicService
            out = AcademicService(conn).set_wishlist(uid, list(args["codes"]))
            crud.audit(conn, uid, "wishlist", "academic", None, {"codes": out}, now, "agent")
        results.append({"type": typ, "result": out})
    return results


def pick_option(prop: dict, option_id: str | None) -> list[dict]:
    options = jload(prop["options"], None)
    if options:
        if not option_id:
            raise ActionError("OPTION_REQUIRED")
        for o in options:
            if o["id"] == option_id:
                return o["actions"]
        raise ActionError("UNKNOWN_OPTION")
    return jload(prop["actions"], [])


def merge_overrides(actions: list[dict], overrides: list[dict] | None) -> list[dict]:
    """Let the student edit an action before accepting (e.g. a different time). Only ``args`` may change."""
    merged = [dict(a, args=dict(a.get("args", {}))) for a in actions]
    for o in overrides or []:
        idx = int(o["index"])
        if not 0 <= idx < len(merged):
            raise ActionError("BAD_OVERRIDE")
        allowed = {k: v for k, v in (o.get("args") or {}).items() if k not in ("blocks", "split", "changes", "id", "event_id", "project_id")}
        merged[idx]["args"].update(allowed)
    return merged


def resolve(conn: sqlite3.Connection, user: dict, proposal_id: int, now: datetime, accept: bool,
            option_id: str | None = None, overrides: list[dict] | None = None) -> dict:
    prop = q1(conn, "SELECT * FROM ai_proposals WHERE id=? AND user_id=?", (proposal_id, user["id"]))
    if prop is None:
        raise ActionError("PROPOSAL_NOT_FOUND", 404)
    if prop["status"] != "pending":
        raise ActionError("PROPOSAL_CLOSED", 409)
    if not accept:
        conn.execute("UPDATE ai_proposals SET status='rejected', resolved_at=? WHERE id=?", (fmt_dt(now), proposal_id))
        crud.audit(conn, user["id"], "reject", "ai_proposal", proposal_id, {"title": prop["title"]}, now)
        return {"status": "rejected", "results": []}
    actions = merge_overrides(pick_option(prop, option_id), overrides)
    results = execute(conn, user, actions, now)
    conn.execute("UPDATE ai_proposals SET status='accepted', resolved_at=? WHERE id=?", (fmt_dt(now), proposal_id))
    crud.audit(conn, user["id"], "accept", "ai_proposal", proposal_id,
               {"title": prop["title"], "intent": prop["intent"], "actions": [a["type"] for a in actions], "edited": bool(overrides)}, now, "agent")
    return {"status": "accepted", "results": results}
