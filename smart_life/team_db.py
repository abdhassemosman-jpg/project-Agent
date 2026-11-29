"""Team projects: database glue around the pure logic in ``team.py``.

Privacy rule enforced here: teammates only ever see name, role, skills, the project tasks and (if the
member allows it) a workload percentage. Calendar events, courses, grades and personal tasks never
leave the owner's own account.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from typing import Optional

from . import team
from .calendar_svc import HIGH_STAKES, free_intervals, merge_intervals, occurrences
from .db import ex, jdump, jload, q, q1
from .notifications import both
from .snapshot import load_settings
from .timeutil import at, fmt_dt, hm_to_min, parse_dt

PROJECT_SHARE = 0.35  # share of a member's free time we assume is available for one project
DEFAULT_DAILY_MINUTES = 90  # used when a member does not share availability
MAX_ROUNDS = 3
STATUSES = ("not_started", "in_progress", "needs_review", "done")


class TeamError(Exception):
    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.code, self.status = code, status


# ---------------------------------------------------------------------------------- access
def member_row(conn, project_id: int, user_id: int) -> Optional[dict]:
    return q1(conn, "SELECT * FROM project_members WHERE project_id=? AND user_id=?", (project_id, user_id))


def require_member(conn, project_id: int, user_id: int) -> dict:
    p = q1(conn, "SELECT * FROM projects WHERE id=?", (project_id,))
    if p is None or member_row(conn, project_id, user_id) is None:
        raise TeamError("PROJECT_NOT_FOUND", 404)  # same answer for "missing" and "not yours"
    return p


def require_owner(conn, project_id: int, user_id: int) -> dict:
    p = require_member(conn, project_id, user_id)
    if p["owner_id"] != user_id:
        raise TeamError("OWNER_ONLY", 403)
    return p


# ---------------------------------------------------------------------------------- projects
def create_project(conn, owner_id: int, name: str, description: str, requirements: str, deadline: str, now: datetime, skills: str = "") -> int:
    pid = ex(conn, "INSERT INTO projects(owner_id,name,description,requirements,deadline,created_at) VALUES (?,?,?,?,?,?)",
             (owner_id, name.strip(), description, requirements, deadline, fmt_dt(now)))
    ex(conn, "INSERT INTO project_members(project_id,user_id,role,skills) VALUES (?,?,?,?)", (pid, owner_id, "owner", skills))
    audit(conn, owner_id, "create", "project", pid, {"name": name}, now)
    return pid


def audit(conn, user_id: Optional[int], action: str, entity: str, entity_id: Optional[int], detail: dict, now: datetime, via: str = "user") -> None:
    ex(conn, "INSERT INTO audit_log(user_id,action,entity,entity_id,detail,via,created_at) VALUES (?,?,?,?,?,?,?)",
       (user_id, action, entity, entity_id, jdump(detail), via, fmt_dt(now)))


def add_member(conn, project_id: int, email: str, skills: str, now: datetime, by: int) -> dict:
    email = email.strip().lower()
    u = q1(conn, "SELECT id,name FROM users WHERE email=?", (email,))
    if u is None:
        ex(conn, "INSERT OR REPLACE INTO project_invites(project_id,email,skills) VALUES (?,?,?)", (project_id, email, skills))
        audit(conn, by, "invite", "project", project_id, {"email": email}, now)
        return {"invited": True, "email": email}
    if member_row(conn, project_id, u["id"]):
        raise TeamError("ALREADY_MEMBER", 409)
    ex(conn, "INSERT INTO project_members(project_id,user_id,role,skills) VALUES (?,?,?,?)", (project_id, u["id"], "member", skills))
    audit(conn, by, "add_member", "project", project_id, {"user_id": u["id"]}, now)
    return {"invited": False, "user_id": u["id"], "name": u["name"]}


def claim_invites(conn, user_id: int, email: str) -> None:
    for inv in q(conn, "SELECT * FROM project_invites WHERE email=?", (email.lower(),)):
        ex(conn, "INSERT OR IGNORE INTO project_members(project_id,user_id,role,skills) VALUES (?,?,?,?)",
           (inv["project_id"], user_id, "member", inv["skills"]))
        ex(conn, "DELETE FROM project_invites WHERE project_id=? AND email=?", (inv["project_id"], inv["email"]))


def remove_member(conn, project_id: int, user_id: int, now: datetime, by: int) -> None:
    p = q1(conn, "SELECT owner_id FROM projects WHERE id=?", (project_id,))
    if p and p["owner_id"] == user_id:
        raise TeamError("CANNOT_REMOVE_OWNER", 400)
    ex(conn, "UPDATE project_tasks SET assignee_id=NULL WHERE project_id=? AND assignee_id=?", (project_id, user_id))
    ex(conn, "DELETE FROM project_members WHERE project_id=? AND user_id=?", (project_id, user_id))
    audit(conn, by, "remove_member", "project", project_id, {"user_id": user_id}, now)


# ---------------------------------------------------------------------------------- tasks
def task_dicts(conn, project_id: int) -> list[dict]:
    out = []
    for t in q(conn, "SELECT * FROM project_tasks WHERE project_id=? ORDER BY id", (project_id,)):
        out.append({**t, "due": parse_dt(t["due_at"]) if t["due_at"] else None,
                    "depends_on": jload(t["depends_on"], []), "skills": [s for s in t["skills"].split(",") if s]})
    return out


def insert_split(conn, project_id: int, split: dict, now: datetime) -> list[int]:
    """Replace untouched tasks with an accepted AI split. Tasks already started or done are kept."""
    keep = q(conn, "SELECT id FROM project_tasks WHERE project_id=? AND status!='not_started'", (project_id,))
    if keep:
        raise TeamError("PROJECT_ALREADY_STARTED", 409)
    ex(conn, "DELETE FROM project_tasks WHERE project_id=?", (project_id,))
    ids: list[int] = []
    for t in split["tasks"]:
        ids.append(ex(conn, "INSERT INTO project_tasks(project_id,title,phase,priority,due_at,est_minutes,skills,created_at) VALUES (?,?,?,?,?,?,?,?)",
                      (project_id, t["title"], t["phase"], t["priority"], t["due_at"], t["est_minutes"], ",".join(t["skills"]), fmt_dt(now))))
    for t, tid in zip(split["tasks"], ids):
        ex(conn, "UPDATE project_tasks SET depends_on=? WHERE id=?", (jdump([ids[i] for i in t["depends_on"]]), tid))
    return ids


def set_status(conn, task_id: int, status: str, user_id: int, now: datetime, actual_minutes: Optional[int] = None) -> dict:
    if status not in STATUSES:
        raise TeamError("INVALID_STATUS")
    t = q1(conn, "SELECT * FROM project_tasks WHERE id=?", (task_id,))
    if t is None:
        raise TeamError("TASK_NOT_FOUND", 404)
    p = require_member(conn, t["project_id"], user_id)
    if t["assignee_id"] != user_id and p["owner_id"] != user_id:
        raise TeamError("NOT_ASSIGNEE", 403)
    started = t["started_at"] or (fmt_dt(now) if status != "not_started" else None)
    completed = fmt_dt(now) if status == "done" else None
    actual = actual_minutes if actual_minutes is not None else t["actual_minutes"]
    ex(conn, "UPDATE project_tasks SET status=?, started_at=?, completed_at=?, actual_minutes=? WHERE id=?",
       (status, started, completed, actual, task_id))
    audit(conn, user_id, "status", "project_task", task_id, {"from": t["status"], "to": status}, now)
    return q1(conn, "SELECT * FROM project_tasks WHERE id=?", (task_id,))  # type: ignore[return-value]


def assign(conn, task_id: int, assignee_id: Optional[int], by: int, now: datetime, via: str = "user") -> None:
    t = q1(conn, "SELECT * FROM project_tasks WHERE id=?", (task_id,))
    if t is None:
        raise TeamError("TASK_NOT_FOUND", 404)
    if assignee_id is not None and member_row(conn, t["project_id"], assignee_id) is None:
        raise TeamError("NOT_A_MEMBER", 400)
    ex(conn, "UPDATE project_tasks SET assignee_id=? WHERE id=?", (assignee_id, task_id))
    audit(conn, by, "assign", "project_task", task_id, {"from": t["assignee_id"], "to": assignee_id}, now, via)


# ---------------------------------------------------------------------------------- members' capacity
def member_infos(conn, project_id: int, now: datetime, deadline: datetime) -> list[team.MemberInfo]:
    """Skills, time available before the deadline and exam dates for each member.

    Exam dates and free time are computed from each member's own calendar but are only returned to the
    allocation code; the API never serialises them.
    """
    infos = []
    days = max(1, min(60, (deadline.date() - now.date()).days))
    for m in q(conn, "SELECT pm.*, u.name FROM project_members pm JOIN users u ON u.id=pm.user_id WHERE pm.project_id=?", (project_id,)):
        uid = m["user_id"]
        s = load_settings(conn, uid)
        events = q(conn, "SELECT * FROM events WHERE user_id=?", (uid,))
        exc: dict[int, set[str]] = {}
        for r in q(conn, "SELECT e.event_id,e.date FROM event_exceptions e JOIN events v ON v.id=e.event_id WHERE v.user_id=?", (uid,)):
            exc.setdefault(r["event_id"], set()).add(r["date"])
        end = at(now.date(), 0) + timedelta(days=days)
        occs = occurrences(events, exc, now, end)
        exams = {parse_dt(o["start_at"]).date() for o in occs if o["kind"] in HIGH_STAKES}
        shared = bool(s["share_availability_with_team"])
        if shared:
            busy = [(parse_dt(o["start_at"]), parse_dt(o["end_at"])) for o in occs]
            free_total = 0
            for i in range(days):
                d = now.date() + timedelta(days=i)
                ws, we = at(d, hm_to_min(s["day_start"])), at(d, hm_to_min(s["day_end"]))
                free_total += sum(int((b - a).total_seconds() // 60) for a, b in free_intervals(max(ws, now), we, busy) if b > a)
            # personal workload already competing for the same hours
            personal = sum(t["est_minutes"] for t in q(conn, "SELECT est_minutes FROM tasks WHERE user_id=? AND status!='done'", (uid,)))
            capacity = max(120, int(PROJECT_SHARE * max(0, free_total - personal)))
        else:
            capacity = DEFAULT_DAILY_MINUTES * days
        current = sum(t["est_minutes"] for t in q(conn, "SELECT est_minutes FROM project_tasks WHERE project_id=? AND assignee_id=? AND status IN ('not_started','in_progress')", (project_id, uid)))
        infos.append(team.MemberInfo(uid, m["name"], team.normalize_skills(m["skills"]), capacity, exams, current, shared))
    return infos


def _allocatable(tasks: list[dict]) -> list[dict]:
    return [t for t in tasks if t["status"] == "not_started" and t["assignee_id"] is None]


def propose_allocation(conn, project_id: int, now: datetime) -> dict:
    p = q1(conn, "SELECT * FROM projects WHERE id=?", (project_id,))
    tasks = _allocatable(task_dicts(conn, project_id))
    infos = member_infos(conn, project_id, now, parse_dt(p["deadline"]))  # type: ignore[index]
    res = team.allocate(tasks, infos)
    changes = [{"task_id": tid, "from": None, "to": uid} for tid, uid in res["assignments"].items()]
    return {"changes": changes, "rationale": _public_rationale(res), "summary": res["summary"], "warnings": res["warnings"]}


def propose_rebalance(conn, project_id: int, now: datetime) -> dict:
    p = q1(conn, "SELECT * FROM projects WHERE id=?", (project_id,))
    tasks = task_dicts(conn, project_id)
    infos = member_infos(conn, project_id, now, parse_dt(p["deadline"]))  # type: ignore[index]
    res = team.rebalance(tasks, infos)
    return {"changes": res["changes"], "rationale": {"loads": res["loads"]}, "summary": {}, "warnings": []}


def _public_rationale(res: dict) -> dict:
    """What teammates may see about *why*: skill match and load, never exam clashes or calendar data."""
    return {"items": [{"task_id": r["task_id"], "user_id": r["user_id"], "match": r["match"], "load_pct": r["load_pct"]} for r in res["rationale"]]}


# ---------------------------------------------------------------------------------- proposals & votes
def create_proposal(conn, project_id: int, created_by: Optional[int], changes: list[dict], rationale: dict, now: datetime,
                    round_no: int = 1, parent_id: Optional[int] = None) -> dict:
    p = q1(conn, "SELECT * FROM projects WHERE id=?", (project_id,))
    changes = [c for c in changes if c.get("to") is not None or c.get("from") is not None]
    if not changes:
        raise TeamError("NOTHING_TO_PROPOSE")
    required = team.required_voters(changes, created_by, p["owner_id"])  # type: ignore[index]
    pid = ex(conn, "INSERT INTO reallocation_proposals(project_id,created_by,round,parent_id,status,changes,rationale,created_at) VALUES (?,?,?,?,?,?,?,?)",
             (project_id, created_by, round_no, parent_id, "pending", jdump(changes), jdump({**rationale, "required": sorted(required)}), fmt_dt(now)))
    audit(conn, created_by, "propose", "reallocation", pid, {"changes": len(changes), "round": round_no}, now, "agent")
    return settle(conn, pid, now)


def proposal_view(conn, proposal_id: int, viewer_id: int) -> dict:
    r = q1(conn, "SELECT * FROM reallocation_proposals WHERE id=?", (proposal_id,))
    if r is None:
        raise TeamError("PROPOSAL_NOT_FOUND", 404)
    require_member(conn, r["project_id"], viewer_id)
    rat = jload(r["rationale"], {})
    votes = {v["user_id"]: v for v in q(conn, "SELECT * FROM reallocation_votes WHERE proposal_id=?", (proposal_id,))}
    names = {m["user_id"]: m["name"] for m in q(conn, "SELECT pm.user_id,u.name FROM project_members pm JOIN users u ON u.id=pm.user_id WHERE pm.project_id=?", (r["project_id"],))}
    titles = {t["id"]: t["title"] for t in q(conn, "SELECT id,title FROM project_tasks WHERE project_id=?", (r["project_id"],))}
    changes = jload(r["changes"], [])
    return {
        "id": r["id"], "project_id": r["project_id"], "round": r["round"], "status": r["status"], "parent_id": r["parent_id"],
        "changes": [{**c, "title": titles.get(c["task_id"], "?"), "from_name": names.get(c.get("from")), "to_name": names.get(c.get("to"))} for c in changes],
        "required": [{"user_id": u, "name": names.get(u, "?"), "vote": (None if u not in votes else bool(votes[u]["approve"])),
                      "reason": votes[u]["reason"] if u in votes else None} for u in rat.get("required", [])],
        "i_must_vote": viewer_id in rat.get("required", []) and viewer_id not in votes and r["status"] == "pending",
        "created_at": r["created_at"],
    }


def pending_for(conn, project_id: int, viewer_id: int) -> list[dict]:
    ids = [r["id"] for r in q(conn, "SELECT id FROM reallocation_proposals WHERE project_id=? ORDER BY id DESC LIMIT 20", (project_id,))]
    return [proposal_view(conn, i, viewer_id) for i in ids]


def settle(conn, proposal_id: int, now: datetime) -> dict:
    r = q1(conn, "SELECT * FROM reallocation_proposals WHERE id=?", (proposal_id,))
    if r["status"] != "pending":  # type: ignore[index]
        return r  # type: ignore[return-value]
    required = set(jload(r["rationale"], {}).get("required", []))  # type: ignore[index]
    votes = {v["user_id"]: bool(v["approve"]) for v in q(conn, "SELECT * FROM reallocation_votes WHERE proposal_id=?", (proposal_id,))}
    state = team.resolve_votes(required, votes)
    if state == "approved":
        for c in jload(r["changes"], []):  # type: ignore[index]
            cur = q1(conn, "SELECT assignee_id,status FROM project_tasks WHERE id=?", (c["task_id"],))
            if cur and cur["status"] != "done":
                assign(conn, c["task_id"], c.get("to"), r["created_by"] or 0, now, "agent")  # type: ignore[index]
        ex(conn, "UPDATE reallocation_proposals SET status='approved' WHERE id=?", (proposal_id,))
    elif state == "rejected":
        ex(conn, "UPDATE reallocation_proposals SET status='rejected' WHERE id=?", (proposal_id,))
        _counter_offer(conn, r, votes, now)  # type: ignore[arg-type]
    return q1(conn, "SELECT * FROM reallocation_proposals WHERE id=?", (proposal_id,))  # type: ignore[return-value]


def vote(conn, proposal_id: int, user_id: int, approve: bool, reason: str, now: datetime) -> dict:
    r = q1(conn, "SELECT * FROM reallocation_proposals WHERE id=?", (proposal_id,))
    if r is None:
        raise TeamError("PROPOSAL_NOT_FOUND", 404)
    require_member(conn, r["project_id"], user_id)
    if r["status"] != "pending":
        raise TeamError("PROPOSAL_CLOSED", 409)
    if user_id not in jload(r["rationale"], {}).get("required", []):
        raise TeamError("NOT_A_VOTER", 403)
    ex(conn, "INSERT OR REPLACE INTO reallocation_votes(proposal_id,user_id,approve,reason) VALUES (?,?,?,?)", (proposal_id, user_id, int(approve), reason[:300]))
    audit(conn, user_id, "vote_yes" if approve else "vote_no", "reallocation", proposal_id, {"reason": reason[:300]}, now)
    settle(conn, proposal_id, now)
    return proposal_view(conn, proposal_id, user_id)


def _counter_offer(conn, r: dict, votes: dict[int, bool], now: datetime) -> None:
    """Negotiation: a refused change is re-planned without the refusing member, up to MAX_ROUNDS."""
    changes = jload(r["changes"], [])
    refusers = {u for u, v in votes.items() if not v}
    exclude = {(c["task_id"], u) for c in changes for u in refusers if u == c.get("to")}
    exclude |= {(t["task_id"], u) for t in _previous_refusals(conn, r) for u in [t["user"]]}
    pr = q1(conn, "SELECT * FROM projects WHERE id=?", (r["project_id"],))
    if r["round"] >= MAX_ROUNDS or not exclude:
        _notify_owner(conn, r, pr, now, both("التفاوض محتاج قرارك", "Negotiation needs your decision"),
                      both("الاقتراح اترفض ومفيش بدائل جديدة. وزّع المهام يدويًا.", "The proposal was rejected and no new option is left. Assign tasks manually."))
        ex(conn, "UPDATE reallocation_proposals SET status='escalated' WHERE id=?", (r["id"],))
        return
    tasks = [t for t in task_dicts(conn, r["project_id"]) if t["id"] in {c["task_id"] for c in changes} and t["status"] != "done"]
    infos = member_infos(conn, r["project_id"], now, parse_dt(pr["deadline"]))  # type: ignore[index]
    res = team.allocate(tasks, infos, exclude)
    new = [{"task_id": tid, "from": next((c.get("from") for c in changes if c["task_id"] == tid), None), "to": uid}
           for tid, uid in res["assignments"].items()]
    new = [c for c in new if c["to"] != c["from"]]
    if not new:
        ex(conn, "UPDATE reallocation_proposals SET status='escalated' WHERE id=?", (r["id"],))
        _notify_owner(conn, r, pr, now, both("التفاوض محتاج قرارك", "Negotiation needs your decision"),
                      both("مفيش توزيع بديل مناسب.", "No suitable alternative allocation exists."))
        return
    create_proposal(conn, r["project_id"], r["created_by"], new, {**_public_rationale(res), "refused_by": sorted(refusers)}, now, r["round"] + 1, r["id"])


def _previous_refusals(conn, r: dict) -> list[dict]:
    out, cur = [], r
    while cur and cur["parent_id"]:
        cur = q1(conn, "SELECT * FROM reallocation_proposals WHERE id=?", (cur["parent_id"],))
        if cur is None:
            break
        for v in q(conn, "SELECT user_id FROM reallocation_votes WHERE proposal_id=? AND approve=0", (cur["id"],)):
            for c in jload(cur["changes"], []):
                if c.get("to") == v["user_id"]:
                    out.append({"task_id": c["task_id"], "user": v["user_id"]})
    return out


def _notify_owner(conn, r: dict, pr: dict, now: datetime, title: dict, body: dict) -> None:
    ex(conn, "INSERT OR IGNORE INTO notifications(user_id,kind,payload,link,dedupe_key,created_at) VALUES (?,?,?,?,?,?)",
       (pr["owner_id"], "project", jdump({"title": title, "body": body}), f"projects/{r['project_id']}", f"esc:{r['id']}", fmt_dt(now)))


# ---------------------------------------------------------------------------------- views
def project_summary(conn, project_id: int, viewer_id: int, now: datetime) -> dict:
    p = require_member(conn, project_id, viewer_id)
    tasks = task_dicts(conn, project_id)
    infos = member_infos(conn, project_id, now, parse_dt(p["deadline"]))
    names = {m.user_id: m.name for m in infos}
    load_pct = {}
    for m in infos:
        mine = sum(t["est_minutes"] for t in tasks if t["assignee_id"] == m.user_id and t["status"] in ("not_started", "in_progress"))
        load_pct[m.user_id] = round(100 * mine / max(1, m.capacity_minutes))
    delays = team.detect_delays(tasks, now, parse_dt(p["deadline"]), parse_dt(p["created_at"]), load_pct)
    members = []
    for mem in q(conn, "SELECT pm.*, u.name FROM project_members pm JOIN users u ON u.id=pm.user_id WHERE pm.project_id=?", (project_id,)):
        s = load_settings(conn, mem["user_id"])
        mine = [t for t in tasks if t["assignee_id"] == mem["user_id"]]
        members.append({
            "user_id": mem["user_id"], "name": mem["name"], "role": mem["role"], "skills": [x for x in mem["skills"].split(",") if x],
            "open_tasks": sum(1 for t in mine if t["status"] != "done"), "done_tasks": sum(1 for t in mine if t["status"] == "done"),
            # workload only if the member agreed to share availability (viewing yourself is always allowed)
            "load_pct": load_pct.get(mem["user_id"]) if (s["share_availability_with_team"] or mem["user_id"] == viewer_id) else None,
        })
    invites = [i["email"] for i in q(conn, "SELECT email FROM project_invites WHERE project_id=?", (project_id,))] if p["owner_id"] == viewer_id else []
    return {
        "id": p["id"], "name": p["name"], "description": p["description"], "requirements": p["requirements"], "deadline": p["deadline"],
        "owner_id": p["owner_id"], "is_owner": p["owner_id"] == viewer_id, "members": members, "invites": invites,
        "tasks": [{"id": t["id"], "title": t["title"], "phase": t["phase"], "assignee_id": t["assignee_id"],
                   "assignee_name": names.get(t["assignee_id"]), "status": t["status"], "priority": t["priority"],
                   "due_at": t["due_at"], "est_minutes": t["est_minutes"], "depends_on": t["depends_on"], "skills": t["skills"]} for t in tasks],
        "progress_pct": delays["progress_pct"], "expected_pct": delays["expected_pct"],
        "delays": delays["issues"], "deadline_at_risk": delays["deadline_at_risk"], "days_left": delays["days_left"],
        "pending_votes": sum(1 for pv in pending_for(conn, project_id, viewer_id) if pv["i_must_vote"]),
    }


def list_projects(conn, user_id: int, now: datetime) -> list[dict]:
    out = []
    for r in q(conn, "SELECT p.id FROM projects p JOIN project_members m ON m.project_id=p.id WHERE m.user_id=? ORDER BY p.deadline", (user_id,)):
        s = project_summary(conn, r["id"], user_id, now)
        out.append({k: s[k] for k in ("id", "name", "deadline", "progress_pct", "expected_pct", "deadline_at_risk", "days_left", "is_owner", "pending_votes")}
                   | {"members": len(s["members"]), "tasks": len(s["tasks"]), "late": len(s["delays"])})
    return out
