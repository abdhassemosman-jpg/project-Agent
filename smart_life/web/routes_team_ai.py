"""Team projects and the AI assistant."""

from __future__ import annotations

from .. import crud, team, team_db
from ..agents import actions, orchestrator
from ..db import q, q1
from ..timeutil import fmt_dt, parse_dt
from .base import ApiError, Req

TeamError = team_db.TeamError


# ---------------------------------------------------------------------------------- projects
def projects_list(r: Req):
    return {"items": team_db.list_projects(r.conn, r.uid, r.now)}


def project_create(r: Req):
    name = str(r.body.get("name", "")).strip()
    if not 1 <= len(name) <= 120:
        raise ApiError("INVALID_NAME", 400, "name")
    try:
        deadline = fmt_dt(parse_dt(str(r.body.get("deadline", ""))))
    except Exception:
        raise ApiError("BAD_DATETIME", 400, "deadline") from None
    if parse_dt(deadline) <= r.now:
        raise ApiError("DEADLINE_IN_PAST", 400, "deadline")
    pid = team_db.create_project(r.conn, r.uid, name, str(r.body.get("description", ""))[:2000], str(r.body.get("requirements", ""))[:4000], deadline, r.now,
                                 str(r.body.get("skills", ""))[:200])
    r.status = 201
    return {"id": pid}


def project_get(r: Req):
    return team_db.project_summary(r.conn, r.path_int("id"), r.uid, r.now)


def project_delete(r: Req):
    pid = r.path_int("id")
    team_db.require_owner(r.conn, pid, r.uid)
    r.conn.execute("DELETE FROM projects WHERE id=?", (pid,))
    team_db.audit(r.conn, r.uid, "delete", "project", pid, {}, r.now)


def member_add(r: Req):
    pid = r.path_int("id")
    team_db.require_owner(r.conn, pid, r.uid)
    r.require("email")
    r.status = 201
    return team_db.add_member(r.conn, pid, str(r.body["email"]), str(r.body.get("skills", ""))[:200], r.now, r.uid)


def member_remove(r: Req):
    pid, uid = r.path_int("id"), r.path_int("uid")
    p = team_db.require_member(r.conn, pid, r.uid)
    if p["owner_id"] != r.uid and uid != r.uid:
        raise ApiError("OWNER_ONLY", 403)
    team_db.remove_member(r.conn, pid, uid, r.now, r.uid)


def member_skills(r: Req):
    pid = r.path_int("id")
    team_db.require_member(r.conn, pid, r.uid)
    r.conn.execute("UPDATE project_members SET skills=? WHERE project_id=? AND user_id=?", (str(r.body.get("skills", ""))[:200], pid, r.uid))


def ptask_create(r: Req):
    pid = r.path_int("id")
    team_db.require_owner(r.conn, pid, r.uid)
    title = str(r.body.get("title", "")).strip()
    if not 1 <= len(title) <= 200:
        raise ApiError("INVALID_TITLE", 400, "title")
    try:
        est = int(r.body.get("est_minutes") or 120)
        due = fmt_dt(parse_dt(str(r.body["due_at"]))) if r.body.get("due_at") else None
    except Exception:
        raise ApiError("BAD_INPUT", 400) from None
    tid = r.conn.execute("INSERT INTO project_tasks(project_id,title,phase,priority,due_at,est_minutes,skills,created_at) VALUES (?,?,?,?,?,?,?,?)",
                         (pid, title, str(r.body.get("phase", ""))[:60], int(r.body.get("priority") or 2), due, max(15, min(2400, est)), str(r.body.get("skills", ""))[:200], fmt_dt(r.now))).lastrowid
    team_db.audit(r.conn, r.uid, "create", "project_task", tid, {"title": title}, r.now)
    r.status = 201
    return {"id": tid}


def ptask_update(r: Req):
    tid = r.path_int("id")
    t = q1(r.conn, "SELECT * FROM project_tasks WHERE id=?", (tid,))
    if t is None:
        raise ApiError("NOT_FOUND", 404)
    team_db.require_owner(r.conn, t["project_id"], r.uid)
    new = {"title": str(r.body.get("title", t["title"])).strip()[:200] or t["title"], "phase": str(r.body.get("phase", t["phase"]))[:60],
           "priority": int(r.body.get("priority", t["priority"])), "est_minutes": max(15, min(2400, int(r.body.get("est_minutes", t["est_minutes"])))),
           "due_at": fmt_dt(parse_dt(r.body["due_at"])) if r.body.get("due_at") else (None if "due_at" in r.body else t["due_at"])}
    r.conn.execute("UPDATE project_tasks SET title=?,phase=?,priority=?,est_minutes=?,due_at=? WHERE id=?", (new["title"], new["phase"], new["priority"], new["est_minutes"], new["due_at"], tid))
    team_db.audit(r.conn, r.uid, "update", "project_task", tid, new, r.now)


def ptask_status(r: Req):
    r.require("status")
    am = r.body.get("actual_minutes")
    t = team_db.set_status(r.conn, r.path_int("id"), str(r.body["status"]), r.uid, r.now, int(am) if am not in (None, "") else None)
    return {"task": t}


def ptask_assign(r: Req):
    tid = r.path_int("id")
    t = q1(r.conn, "SELECT project_id FROM project_tasks WHERE id=?", (tid,))
    if t is None:
        raise ApiError("NOT_FOUND", 404)
    team_db.require_owner(r.conn, t["project_id"], r.uid)
    uid = r.body.get("user_id")
    team_db.assign(r.conn, tid, int(uid) if uid not in (None, "") else None, r.uid, r.now)


def split_preview(r: Req):
    pid = r.path_int("id")
    p = team_db.require_owner(r.conn, pid, r.uid)
    return team.split_project(p["name"], p["description"] or "", p["requirements"] or "", parse_dt(p["deadline"]), r.now, r.lang)


def split_apply(r: Req):
    pid = r.path_int("id")
    p = team_db.require_owner(r.conn, pid, r.uid)
    res = team.split_project(p["name"], p["description"] or "", p["requirements"] or "", parse_dt(p["deadline"]), r.now, r.lang)
    ids = team_db.insert_split(r.conn, pid, res, r.now)
    team_db.audit(r.conn, r.uid, "split_apply", "project", pid, {"tasks": len(ids)}, r.now)
    return {"created": len(ids)}


def allocate_preview(r: Req):
    pid = r.path_int("id")
    team_db.require_member(r.conn, pid, r.uid)
    a = team_db.propose_allocation(r.conn, pid, r.now) if r.arg("mode", "allocate") == "allocate" else team_db.propose_rebalance(r.conn, pid, r.now)
    names = {m["user_id"]: m["name"] for m in team_db.project_summary(r.conn, pid, r.uid, r.now)["members"]}
    titles = {t["id"]: t["title"] for t in q(r.conn, "SELECT id,title FROM project_tasks WHERE project_id=?", (pid,))}
    return {"changes": [{**c, "title": titles.get(c["task_id"]), "to_name": names.get(c["to"]), "from_name": names.get(c.get("from"))} for c in a["changes"]]}


def allocate_propose(r: Req):
    """Create the team-approval proposal. Recomputed server-side; teammates must approve before anything changes."""
    pid = r.path_int("id")
    team_db.require_member(r.conn, pid, r.uid)
    mode = r.body.get("mode", "allocate")
    a = team_db.propose_allocation(r.conn, pid, r.now) if mode == "allocate" else team_db.propose_rebalance(r.conn, pid, r.now)
    prop = team_db.create_proposal(r.conn, pid, r.uid, a["changes"], a["rationale"], r.now)
    r.status = 201
    return {"proposal": team_db.proposal_view(r.conn, prop["id"], r.uid)}


def proposals_list(r: Req):
    pid = r.path_int("id")
    team_db.require_member(r.conn, pid, r.uid)
    return {"items": team_db.pending_for(r.conn, pid, r.uid)}


def proposal_vote(r: Req):
    if "approve" not in r.body:
        raise ApiError("REQUIRED", 400, "approve")
    return {"proposal": team_db.vote(r.conn, r.path_int("pid"), r.uid, bool(r.body["approve"]), str(r.body.get("reason", "")), r.now)}


# ---------------------------------------------------------------------------------- AI assistant
def ai_chat(r: Req):
    msg = str(r.body.get("message", "")).strip()
    if not msg:
        raise ApiError("REQUIRED", 400, "message")
    if len(msg) > 1000:
        raise ApiError("TOO_LONG", 400, "message")
    return orchestrator.handle_message(r.conn, r.user, msg, r.lang, r.now)


def ai_history(r: Req):
    return {"items": orchestrator.history(r.conn, r.uid, r.int_arg("limit", 40, 1, 200))}


def ai_pending(r: Req):
    ids = [x["id"] for x in q(r.conn, "SELECT id FROM ai_proposals WHERE user_id=? AND status='pending' ORDER BY id DESC LIMIT 30", (r.uid,))]
    return {"items": [orchestrator.proposal_view(r.conn, r.uid, i) for i in ids]}


def ai_accept(r: Req):
    pid = r.path_int("id")
    out = actions.resolve(r.conn, r.user, pid, r.now, True, r.body.get("option_id"), r.body.get("overrides"))
    return {**out, "proposal": orchestrator.proposal_view(r.conn, r.uid, pid)}


def ai_reject(r: Req):
    pid = r.path_int("id")
    out = actions.resolve(r.conn, r.user, pid, r.now, False)
    return {**out, "proposal": orchestrator.proposal_view(r.conn, r.uid, pid)}
