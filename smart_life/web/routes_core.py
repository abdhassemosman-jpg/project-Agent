"""Account, settings, privacy, dashboard, notifications."""

from __future__ import annotations

import re
from datetime import timedelta

from .. import crud, notifications as notif, planner, risk as risk_mod, team_db
from ..academic_svc import AcademicError, AcademicService
from ..calendar_svc import HIGH_STAKES, occurrences
from ..db import ex, q, q1
from ..security import LoginThrottle, create_session, destroy_session, hash_password, verify_password
from ..snapshot import SETTINGS_DEFAULTS, load_settings, load_snapshot
from ..texts import L
from ..timeutil import at, fmt_date, fmt_dt, hm_to_min, parse_dt
from .base import ApiError, Req

THROTTLE = LoginThrottle(8, 300)
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
_HM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
BOOL_SETTINGS = ("notif_event_reminders", "notif_task_deadlines", "notif_risk_alerts", "notif_project_alerts",
                 "share_availability_with_team", "share_level_with_team", "ai_llm_enabled",
                 "perm_calendar", "perm_tasks", "perm_habits", "perm_projects", "perm_academic")


def _public_user(u: dict) -> dict:
    return {"id": u["id"], "email": u["email"], "name": u["name"], "lang": u["lang"]}


# ---------------------------------------------------------------------------------- auth
def register(r: Req):
    name, email, password = str(r.body.get("name", "")).strip(), str(r.body.get("email", "")).strip().lower(), str(r.body.get("password", ""))
    lang = "en" if r.body.get("lang") == "en" else "ar"
    if not 1 <= len(name) <= 80:
        raise ApiError("INVALID_NAME", 400, "name")
    if not _EMAIL.match(email):
        raise ApiError("INVALID_EMAIL", 400, "email")
    if not 8 <= len(password) <= 128:
        raise ApiError("WEAK_PASSWORD", 400, "password")
    if q1(r.conn, "SELECT 1 FROM users WHERE email=?", (email,)):
        raise ApiError("EMAIL_TAKEN", 409, "email")
    uid = ex(r.conn, "INSERT INTO users(email,name,password_hash,lang,created_at) VALUES (?,?,?,?,?)", (email, name, hash_password(password), lang, fmt_dt(r.now)))
    load_settings(r.conn, uid)
    team_db.claim_invites(r.conn, uid, email)
    r.set_cookie = create_session(r.conn, uid, r.now)
    r.status = 201
    return {"user": {"id": uid, "email": email, "name": name, "lang": lang}}


def login(r: Req):
    email, password = str(r.body.get("email", "")).strip().lower(), str(r.body.get("password", ""))
    key = f"{email}|{r.request.client.host if r.request.client else '-'}"
    if THROTTLE.blocked(key):
        raise ApiError("TOO_MANY_ATTEMPTS", 429)
    row = q1(r.conn, "SELECT * FROM users WHERE email=?", (email,))
    ok = verify_password(password, row["password_hash"] if row else "scrypt$00$00")
    if not row or not ok:
        THROTTLE.fail(key)
        raise ApiError("INVALID_CREDENTIALS", 401)
    THROTTLE.clear(key)
    r.set_cookie = create_session(r.conn, row["id"], r.now)
    return {"user": _public_user(row)}


def logout(r: Req):
    destroy_session(r.conn, r.token)
    r.clear_cookie = True


def me(r: Req):
    return {"user": _public_user(r.user)}


def update_me(r: Req):
    name = str(r.body.get("name", r.user["name"])).strip()
    lang = r.body.get("lang", r.user["lang"])
    if not 1 <= len(name) <= 80:
        raise ApiError("INVALID_NAME", 400, "name")
    if lang not in ("ar", "en"):
        raise ApiError("INVALID_LANG", 400, "lang")
    r.conn.execute("UPDATE users SET name=?, lang=? WHERE id=?", (name, lang, r.uid))
    return {"user": {**_public_user(r.user), "name": name, "lang": lang}}


def change_password(r: Req):
    row = q1(r.conn, "SELECT password_hash FROM users WHERE id=?", (r.uid,))
    if not verify_password(str(r.body.get("current", "")), row["password_hash"]):  # type: ignore[index]
        raise ApiError("INVALID_CREDENTIALS", 401, "current")
    new = str(r.body.get("new", ""))
    if not 8 <= len(new) <= 128:
        raise ApiError("WEAK_PASSWORD", 400, "new")
    r.conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(new), r.uid))
    r.conn.execute("DELETE FROM sessions WHERE user_id=? AND token_hash!=?", (r.uid, __import__("hashlib").sha256((r.token or "").encode()).hexdigest()))
    crud.audit(r.conn, r.uid, "change_password", "user", r.uid, {}, r.now)


# ---------------------------------------------------------------------------------- settings & privacy
def get_settings(r: Req):
    return {"settings": {k: v for k, v in load_settings(r.conn, r.uid).items() if k != "user_id"}, "defaults": SETTINGS_DEFAULTS}


def patch_settings(r: Req):
    cur = load_settings(r.conn, r.uid)
    new: dict = {}
    for k, v in r.body.items():
        if k in ("day_start", "day_end"):
            if not isinstance(v, str) or not _HM.match(v):
                raise ApiError("BAD_TIME", 400, k)
            new[k] = v
        elif k in ("max_focus_minutes", "notif_minutes_before"):
            lo, hi = (60, 720) if k == "max_focus_minutes" else (5, 1440)
            try:
                n = int(v)
            except (TypeError, ValueError):
                raise ApiError("BAD_NUMBER", 400, k) from None
            if not lo <= n <= hi:
                raise ApiError("OUT_OF_RANGE", 400, k)
            new[k] = n
        elif k in BOOL_SETTINGS:
            new[k] = int(bool(v))
        else:
            raise ApiError("UNKNOWN_SETTING", 400, k)
    merged = {**cur, **new}
    if hm_to_min(merged["day_end"]) <= hm_to_min(merged["day_start"]):
        raise ApiError("END_BEFORE_START", 400, "day_end")
    if new:
        r.conn.execute("UPDATE user_settings SET " + ",".join(f"{k}=?" for k in new) + " WHERE user_id=?", (*new.values(), r.uid))
        crud.audit(r.conn, r.uid, "update_settings", "settings", None, new, r.now)
    return get_settings(r)


def audit_log(r: Req):
    rows = q(r.conn, "SELECT id,action,entity,entity_id,detail,via,created_at FROM audit_log WHERE user_id=? ORDER BY id DESC LIMIT ?", (r.uid, r.int_arg("limit", 100, 1, 500)))
    return {"items": rows}


def export_data(r: Req):
    uid = r.uid
    user = q1(r.conn, "SELECT id,email,name,lang,created_at FROM users WHERE id=?", (uid,))
    tables = {
        "settings": "SELECT * FROM user_settings WHERE user_id=?", "academic_profile": "SELECT * FROM academic_profiles WHERE user_id=?",
        "courses_taken": "SELECT * FROM student_courses WHERE user_id=?", "wishlist": "SELECT * FROM wishlist_courses WHERE user_id=?",
        "events": "SELECT * FROM events WHERE user_id=?", "tasks": "SELECT * FROM tasks WHERE user_id=?",
        "scheduled_blocks": "SELECT * FROM scheduled_blocks WHERE user_id=?", "habits": "SELECT * FROM habits WHERE user_id=?",
        "notifications": "SELECT * FROM notifications WHERE user_id=?", "ai_messages": "SELECT id,role,content,created_at FROM ai_messages WHERE user_id=?",
        "ai_proposals": "SELECT id,intent,agent,title,summary,status,created_at FROM ai_proposals WHERE user_id=?",
        "audit_log": "SELECT * FROM audit_log WHERE user_id=?",
        "event_exceptions": "SELECT e.* FROM event_exceptions e JOIN events v ON v.id=e.event_id WHERE v.user_id=?",
        "habit_logs": "SELECT l.* FROM habit_logs l JOIN habits h ON h.id=l.habit_id WHERE h.user_id=?",
        "project_tasks_assigned": "SELECT * FROM project_tasks WHERE assignee_id=?",
        "projects": "SELECT p.id,p.name,p.deadline,m.role,m.skills FROM projects p JOIN project_members m ON m.project_id=p.id WHERE m.user_id=?",
    }
    return {"exported_at": fmt_dt(r.now), "user": user, **{k: q(r.conn, sql, (uid,)) for k, sql in tables.items()}}


def delete_account(r: Req):
    row = q1(r.conn, "SELECT password_hash FROM users WHERE id=?", (r.uid,))
    if not verify_password(str(r.body.get("password", "")), row["password_hash"]):  # type: ignore[index]
        raise ApiError("INVALID_CREDENTIALS", 401, "password")
    crud.wipe_user_data(r.conn, r.uid)
    r.clear_cookie = True


def clear_ai_history(r: Req):
    r.conn.execute("DELETE FROM ai_messages WHERE user_id=?", (r.uid,))
    r.conn.execute("DELETE FROM ai_proposals WHERE user_id=? AND status!='pending'", (r.uid,))
    crud.audit(r.conn, r.uid, "clear", "ai_history", None, {}, r.now)


# ---------------------------------------------------------------------------------- notifications
def _refresh_notifications(r: Req) -> None:
    snap = load_snapshot(r.conn, r.uid, r.now)
    prob = False
    if snap.settings["perm_academic"]:
        try:
            svc = AcademicService(r.conn)
            if svc.profile(r.uid)["program_code"]:
                prob = svc.advisor.standing(svc.student(r.uid)).dismissal.on_probation
        except AcademicError:
            pass
    notif.generate(r.conn, snap, risk_mod.assess_risk(snap, None, prob))


def list_notifications(r: Req):
    _refresh_notifications(r)
    items = notif.list_for_user(r.conn, r.uid, r.lang, 40)
    return {"items": items, "unread": sum(1 for i in items if not i["read"])}


def read_notification(r: Req):
    r.conn.execute("UPDATE notifications SET read=1 WHERE id=? AND user_id=?", (r.path_int("id"), r.uid))


def read_all_notifications(r: Req):
    r.conn.execute("UPDATE notifications SET read=1 WHERE user_id=?", (r.uid,))


# ---------------------------------------------------------------------------------- dashboard
def dashboard(r: Req):
    now, today = r.now, r.now.date()
    snap = load_snapshot(r.conn, r.uid, now)
    start = at(today, 0)
    occs = occurrences(snap.events, snap.exceptions, start, start + timedelta(days=8))
    plan = planner.plan_range(snap, today, 1)
    risk = risk_mod.assess_risk(snap, None, False)
    ranked = sorted((i for i in snap.items if i["status"] != "done"), key=lambda i: -planner.priority_score(i, now))
    done_today = {(l["habit_id"]) for l in snap.habit_logs if l["date"] == fmt_date(today) and l["done"]}
    habits_today = [{"id": h["id"], "name": h["name"], "category": h["category"], "preferred_time": h["preferred_time"], "duration_min": h["duration_min"], "done": h["id"] in done_today}
                    for h in snap.habits if planner.habit_due_on(h, today)]
    upcoming = [{"kind": "task", "title": i["title"], "at": i["due_at"], "ref": i["key"], "project": i["project_name"]} for i in snap.items
                if i["status"] != "done" and i["due"] and now <= i["due"] <= start + timedelta(days=8)]
    upcoming += [{"kind": o["kind"], "title": o["title"], "at": o["start_at"], "ref": o["key"], "project": None} for o in occs if o["kind"] in HIGH_STAKES]
    upcoming.sort(key=lambda x: x["at"])
    academic = None
    try:
        if snap.settings["perm_academic"]:
            ov = AcademicService(r.conn).overview(r.uid, r.lang)
            if ov["ready"]:
                s = ov["standing"]
                academic = {"program": ov["program"]["code"], "cgpa": s["cgpa"], "passed_credits": s["passed_credits"], "total_hours": ov["program"]["total_hours"],
                            "progress_pct": s["progress_pct"], "level": s["level"], "on_probation": s["on_probation"]}
    except AcademicError:
        pass
    projects = team_db.list_projects(r.conn, r.uid, now)
    return {
        "now": fmt_dt(now),
        "today_events": [o for o in occs if o["date"] == fmt_date(today)],
        "today_plan": plan.blocks, "plan_adjustments": plan.adjustments,
        "priorities": [{k: i[k] for k in ("key", "ref_type", "ref_id", "title", "due_at", "est", "priority", "status", "project_name")} for i in ranked[:5]],
        "upcoming": upcoming[:8], "risk": {"score": risk["score"], "level": risk["level"], "factor_texts": [risk_mod.risk_text(L(r.lang), f) for f in risk["factors"]],
                 "suggestion_texts": [risk_mod.risk_text(L(r.lang), x) for x in risk["suggestions"]]},
        "habits_today": habits_today, "academic": academic, "projects": projects[:5],
        "counts": {"open_tasks": len(ranked), "overdue": sum(1 for i in ranked if i["due"] and i["due"] < now),
                   "pending_proposals": q1(r.conn, "SELECT COUNT(*) c FROM ai_proposals WHERE user_id=? AND status='pending'", (r.uid,))["c"],  # type: ignore[index]
                   "unread_notifications": q1(r.conn, "SELECT COUNT(*) c FROM notifications WHERE user_id=? AND read=0", (r.uid,))["c"]},  # type: ignore[index]
        "pace": planner.reflection(snap)["global"],
    }
