"""Academic advisor, calendar, tasks, planner, habits, risk."""

from __future__ import annotations

from datetime import timedelta

from .. import crud, planner, risk as risk_mod
from ..academic_svc import AcademicService, current_term, term_label
from ..calendar_svc import find_conflicts, occurrences
from ..catalog_store import regulation_info
from ..db import q, q1
from ..snapshot import load_snapshot
from ..timeutil import at, fmt_date, fmt_dt, parse_date, parse_dt
from .base import ApiError, Req


def _flag(r: Req, name: str, default: bool = False) -> bool:
    v = r.arg(name)
    return default if v is None else v.lower() in ("1", "true", "yes")


def _date_arg(r: Req, name: str, default):
    v = r.arg(name)
    if v is None:
        return default
    try:
        return parse_date(v[:10])
    except Exception:
        raise ApiError("BAD_DATE", 400, name) from None


# ---------------------------------------------------------------------------------- academic
def ac_overview(r: Req):
    return AcademicService(r.conn).overview(r.uid, r.lang)


def ac_catalog(r: Req):
    return AcademicService(r.conn).catalog_view(r.arg("program"))


def ac_regulation(r: Req):
    return {"regulation": regulation_info(r.conn)}


def ac_set_profile(r: Req):
    AcademicService(r.conn).set_profile(r.uid, r.body.get("program_code") or None, (str(r.body.get("university_id") or "")[:30] or None), r.now.date())
    crud.audit(r.conn, r.uid, "update", "academic_profile", None, {"program": r.body.get("program_code")}, r.now)
    return AcademicService(r.conn).overview(r.uid, r.lang)


def ac_records(r: Req):
    svc = AcademicService(r.conn)
    rows = svc.records(r.uid)
    for x in rows:
        x["course_name"] = svc.catalog.courses[x["course_code"]].name if x["course_code"] in svc.catalog.courses else x["course_code"]
        x["term_label"] = term_label(x["term_year"], x["term_season"], r.lang)
    return {"items": rows}


def ac_upsert_record(r: Req):
    r.require("course_code", "term_year", "term_season", "status")
    svc = AcademicService(r.conn)
    try:
        year, season = int(r.body["term_year"]), int(r.body["term_season"])
    except (TypeError, ValueError):
        raise ApiError("BAD_TERM", 400) from None
    rid = svc.upsert_record(r.uid, str(r.body["course_code"]).upper(), year, season, str(r.body["status"]), r.body.get("letter"))
    crud.audit(r.conn, r.uid, "upsert", "student_course", rid, {"course": r.body["course_code"], "status": r.body["status"]}, r.now)
    r.status = 201
    return {"id": rid}


def ac_delete_record(r: Req):
    if not AcademicService(r.conn).delete_record(r.uid, r.path_int("id")):
        raise ApiError("NOT_FOUND", 404)
    crud.audit(r.conn, r.uid, "delete", "student_course", r.path_int("id"), {}, r.now)


def ac_scenarios(r: Req):
    return AcademicService(r.conn).scenarios(r.uid, r.lang, summer=_flag(r, "summer"), graduating=_flag(r, "graduating"))


def ac_validate(r: Req):
    codes = r.body.get("codes")
    if not isinstance(codes, list) or len(codes) > 20:
        raise ApiError("BAD_CODES", 400, "codes")
    return AcademicService(r.conn).validate(r.uid, [str(c).upper() for c in codes], r.lang, summer=bool(r.body.get("summer")),
                                            graduating=bool(r.body.get("graduating")), allow_improvement=bool(r.body.get("allow_improvement")))


def ac_prereq(r: Req):
    code = r.request.path_params["code"].upper()
    svc = AcademicService(r.conn)
    if code not in svc.catalog.courses:
        raise ApiError("UNKNOWN_COURSE", 404)
    return svc.prereq(r.uid, code, r.lang)


def ac_get_wishlist(r: Req):
    return {"codes": AcademicService(r.conn).wishlist(r.uid)}


def ac_set_wishlist(r: Req):
    codes = r.body.get("codes")
    if not isinstance(codes, list) or len(codes) > 20:
        raise ApiError("BAD_CODES", 400, "codes")
    return {"codes": AcademicService(r.conn).set_wishlist(r.uid, [str(c).upper() for c in codes])}


# ---------------------------------------------------------------------------------- calendar
def cal_range(r: Req):
    start = _date_arg(r, "start", r.now.date())
    days = r.int_arg("days", 7, 1, 42)
    s = at(start, 0)
    snap = load_snapshot(r.conn, r.uid, r.now)
    occs = occurrences(snap.events, snap.exceptions, s, s + timedelta(days=days), include_cancelled=True)
    live = [o for o in occs if not o["cancelled"]]
    blocks = q(r.conn, "SELECT * FROM scheduled_blocks WHERE user_id=? AND date>=? AND date<? ORDER BY start_at", (r.uid, fmt_date(start), fmt_date(start + timedelta(days=days))))
    deadlines = [{"key": i["key"], "ref_type": i["ref_type"], "ref_id": i["ref_id"], "title": i["title"], "due_at": i["due_at"], "status": i["status"], "project_name": i["project_name"]}
                 for i in snap.items if i["due"] and s <= i["due"] < s + timedelta(days=days)]
    return {"start": fmt_date(start), "days": days, "occurrences": occs, "conflicts": find_conflicts(live), "blocks": blocks, "deadlines": deadlines}


def cal_conflicts(r: Req):
    s = at(r.now.date(), 0)
    snap = load_snapshot(r.conn, r.uid, r.now)
    occs = occurrences(snap.events, snap.exceptions, s, s + timedelta(days=r.int_arg("days", 14, 1, 60)))
    return {"conflicts": find_conflicts(occs)}


def ev_list(r: Req):
    return {"items": q(r.conn, "SELECT * FROM events WHERE user_id=? ORDER BY start_at", (r.uid,))}


def ev_create(r: Req):
    r.status = 201
    ev = crud.create_event(r.conn, r.uid, r.body, r.now)
    s = at(parse_dt(ev["start_at"]).date(), 0)
    snap = load_snapshot(r.conn, r.uid, r.now)
    occs = occurrences(snap.events, snap.exceptions, parse_dt(ev["start_at"]), parse_dt(ev["end_at"]))
    clashes = [c for c in find_conflicts(occs) if any(str(ev["id"]) == k.split("@")[0] for k in (c["a"], c["b"]))]
    return {"event": ev, "conflicts": clashes}


def ev_update(r: Req):
    return {"event": crud.update_event(r.conn, r.uid, r.path_int("id"), r.body, r.now)}


def ev_delete(r: Req):
    crud.delete_event(r.conn, r.uid, r.path_int("id"), r.now)


def ev_cancel(r: Req):
    r.require("date")
    crud.cancel_occurrence(r.conn, r.uid, r.path_int("id"), str(r.body["date"]), r.now)


def ev_restore(r: Req):
    r.require("date")
    crud.restore_occurrence(r.conn, r.uid, r.path_int("id"), str(r.body["date"]), r.now)


# ---------------------------------------------------------------------------------- tasks
def tasks_list(r: Req):
    snap = load_snapshot(r.conn, r.uid, r.now)
    items = []
    for i in snap.items:
        items.append({"key": i["key"], "ref_type": i["ref_type"], "id": i["ref_id"], "title": i["title"], "due_at": i["due_at"], "est_minutes": i["est"], "priority": i["priority"],
                      "status": i["status"], "raw_status": i["raw_status"], "course_code": i["course_code"], "project_id": i["project_id"], "project_name": i["project_name"],
                      "actual_minutes": i["actual_minutes"], "overdue": bool(i["due"] and i["due"] < r.now and i["status"] != "done"),
                      "score": round(planner.priority_score(i, r.now), 1)})
    status = r.arg("status")
    if status:
        items = [i for i in items if i["status"] == status]
    items.sort(key=lambda i: (i["status"] == "done", -i["score"], i["due_at"] or "9"))
    notes = {t["id"]: t["notes"] for t in q(r.conn, "SELECT id,notes FROM tasks WHERE user_id=?", (r.uid,))}
    for i in items:
        i["notes"] = notes.get(i["id"]) if i["ref_type"] == "task" else None
    return {"items": items, "pace": planner.reflection(snap)["global"]}


def task_create(r: Req):
    r.status = 201
    return {"task": crud.create_task(r.conn, r.uid, r.body, r.now)}


def task_update(r: Req):
    return {"task": crud.update_task(r.conn, r.uid, r.path_int("id"), r.body, r.now)}


def task_delete(r: Req):
    crud.delete_task(r.conn, r.uid, r.path_int("id"), r.now)


def task_status(r: Req):
    r.require("status")
    am = r.body.get("actual_minutes")
    return {"task": crud.set_task_status(r.conn, r.uid, r.path_int("id"), str(r.body["status"]), r.now, int(am) if am not in (None, "") else None)}


# ---------------------------------------------------------------------------------- planner
def _plan(r: Req, start, days: int):
    snap = load_snapshot(r.conn, r.uid, r.now)
    return planner.plan_range(snap, start, days, include_habits=_flag(r, "habits", True)), snap


def plan_preview(r: Req):
    start = _date_arg(r, "start", r.now.date())
    days = r.int_arg("days", 1, 1, 21)
    res, _ = _plan(r, start, days)
    return res.to_dict() | {"start": fmt_date(start), "days": days}


def plan_apply(r: Req):
    """Student pressed "save this plan" in the UI: recompute on the server, never trust client blocks."""
    start = parse_date(str(r.body.get("start") or fmt_date(r.now.date()))[:10])
    days = max(1, min(21, int(r.body.get("days") or 1)))
    res, _ = _plan(r, start, days)
    n = crud.apply_plan(r.conn, r.uid, fmt_date(start), days, res.blocks, r.now)
    return {"saved": n, "plan": res.to_dict()}


def blocks_toggle(r: Req):
    return {"block": crud.toggle_block(r.conn, r.uid, r.path_int("id"), bool(r.body.get("done", True)), r.now)}


def pace(r: Req):
    return planner.reflection(load_snapshot(r.conn, r.uid, r.now))


# ---------------------------------------------------------------------------------- habits
def habits_list(r: Req):
    snap = load_snapshot(r.conn, r.uid, r.now)
    ad = {a["habit_id"]: a for a in planner.habit_adherence(snap)}
    logs = {}
    for l in snap.habit_logs:
        logs.setdefault(l["habit_id"], {})[l["date"]] = bool(l["done"])
    items = []
    for h in snap.habits:
        week = [{"date": fmt_date(r.now.date() - timedelta(days=i)), "due": planner.habit_due_on(h, r.now.date() - timedelta(days=i)),
                 "done": logs.get(h["id"], {}).get(fmt_date(r.now.date() - timedelta(days=i)))} for i in range(6, -1, -1)]
        items.append({**h, "days_list": [int(x) for x in h["days"].split(",") if x], "adherence": ad.get(h["id"]), "week": week})
    return {"items": items}


def habit_create(r: Req):
    r.status = 201
    return {"habit": crud.create_habit(r.conn, r.uid, r.body, r.now)}


def habit_update(r: Req):
    return {"habit": crud.update_habit(r.conn, r.uid, r.path_int("id"), r.body, r.now)}


def habit_delete(r: Req):
    crud.delete_habit(r.conn, r.uid, r.path_int("id"), r.now)


def habit_log(r: Req):
    am = r.body.get("actual_minutes")
    crud.log_habit(r.conn, r.uid, r.path_int("id"), str(r.body.get("date") or fmt_date(r.now.date())), bool(r.body.get("done", True)), int(am) if am not in (None, "") else None, r.now)


def habits_weekly(r: Req):
    snap = load_snapshot(r.conn, r.uid, r.now)
    week_ago = r.now - timedelta(days=7)
    done = [i for i in snap.items if i["status"] == "done" and i["completed_at"] and parse_dt(i["completed_at"]) >= week_ago]
    focus = sum(int((parse_dt(b["end_at"]) - parse_dt(b["start_at"])).total_seconds() // 60) for b in snap.blocks if b["done"] and parse_dt(b["start_at"]) >= week_ago and b["kind"] in ("task", "review"))
    ref = planner.reflection(snap)
    risk = risk_mod.assess_risk(snap, None, False)
    return {"tasks_done": len(done), "tasks_open": sum(1 for i in snap.items if i["status"] != "done"), "focus_minutes": focus,
            "habits": planner.habit_adherence(snap, 7), "pace": ref["global"], "course_pace": ref["courses"], "risk": {"score": risk["score"], "level": risk["level"]}}


def risk_get(r: Req):
    snap = load_snapshot(r.conn, r.uid, r.now)
    prob = False
    try:
        svc = AcademicService(r.conn)
        if snap.settings["perm_academic"] and svc.profile(r.uid)["program_code"]:
            prob = svc.advisor.standing(svc.student(r.uid)).dismissal.on_probation
    except Exception:
        prob = False
    res = risk_mod.assess_risk(snap, None, prob)
    from ..texts import L
    l = L(r.lang)
    res["factor_texts"] = [risk_mod.risk_text(l, f) for f in res["factors"]]
    res["suggestion_texts"] = [risk_mod.risk_text(l, s) for s in res["suggestions"]]
    return res
