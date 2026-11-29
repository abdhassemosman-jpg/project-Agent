"""Read-only tools the agents may call. Each returns data plus a one-line observation (ar/en)."""

from __future__ import annotations

import dataclasses
import re
from datetime import timedelta
from typing import Optional

from .. import academic_svc, planner, risk as risk_mod, team_db
from ..academic_svc import AcademicError, AcademicService
from ..calendar_svc import find_conflicts, occurrences
from ..db import q
from ..snapshot import PROJECT_STATUS_TO_TASK  # noqa: F401  (re-exported for agents)
from ..team import detect_project_type, split_project
from ..timeutil import at, fmt_date, parse_date, parse_dt
from .core import Ctx, ToolOut, tool
from .nlu import normalize


def similarity(query: str, title: str) -> float:
    a = set(re.findall(r"[\w؀-ۿ]+", normalize(query)))
    b = set(re.findall(r"[\w؀-ۿ]+", normalize(title)))
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / min(len(a), len(b)) if inter else (0.5 if normalize(query) in normalize(title) else 0.0)


@tool("calendar.occurrences", "calendar")
def t_occurrences(ctx: Ctx, start: str, end: str) -> ToolOut:
    s, e = parse_dt(start), parse_dt(end)
    occs = occurrences(ctx.snap().events, ctx.snap().exceptions, s, e)
    return ToolOut(occs, f"لقيت {len(occs)} موعد في التقويم", f"Found {len(occs)} calendar occurrences")


@tool("calendar.find_event", "calendar")
def t_find_event(ctx: Ctx, date: str, time: Optional[str] = None, kind: Optional[str] = None,
                 course: Optional[str] = None, title: Optional[str] = None) -> ToolOut:
    d = parse_date(date)
    occs = occurrences(ctx.snap().events, ctx.snap().exceptions, at(d, 0), at(d, 0) + timedelta(days=1))
    scored = []
    for o in occs:
        score = 0.0
        if kind and o["kind"] == kind:
            score += 1
        elif kind and kind in ("lecture", "section", "lab") and o["kind"] in ("lecture", "section", "lab"):
            score += 0.4
        if time and parse_dt(o["start_at"]).strftime("%H:%M") == time:
            score += 2
        if course and o.get("course_code") == course:
            score += 2
        if title:
            score += similarity(title, o["title"]) * 2
        scored.append((score, o))
    if time or course or title or kind:
        best = max((s for s, _ in scored), default=0)
        picked = [o for s, o in scored if s == best and s > 0]
    else:
        picked = occs
    return ToolOut(picked, f"{len(picked)} موعد مطابق من {len(occs)} في اليوم", f"{len(picked)} matching of {len(occs)} events that day")


@tool("calendar.conflicts", "calendar")
def t_conflicts(ctx: Ctx, days: int = 14) -> ToolOut:
    start = at(ctx.now.date(), 0)
    occs = occurrences(ctx.snap().events, ctx.snap().exceptions, start, start + timedelta(days=days))
    found = find_conflicts(occs)
    return ToolOut({"conflicts": found, "occurrences": occs}, f"لقيت {len(found)} تعارض", f"Found {len(found)} conflicts")


@tool("tasks.list_open", "tasks")
def t_list_open(ctx: Ctx) -> ToolOut:
    items = [i for i in ctx.snap().items if i["status"] != "done"]
    return ToolOut(items, f"عندك {len(items)} مهمة مفتوحة", f"{len(items)} open work items")


@tool("tasks.find", "tasks")
def t_find_task(ctx: Ctx, title: str) -> ToolOut:
    rows = [r for r in q(ctx.conn, "SELECT id,title,due_at,status FROM tasks WHERE user_id=?", (ctx.uid,))]
    hits = sorted(((similarity(title, r["title"]), r) for r in rows), key=lambda x: -x[0])
    hits = [r for s, r in hits if s >= 0.5][:5]
    return ToolOut(hits, f"{len(hits)} مهمة مطابقة", f"{len(hits)} matching tasks")


@tool("plan.compute", "tasks")
def t_plan(ctx: Ctx, start: str, days: int, extra_events: Optional[list] = None, extra_items: Optional[list] = None,
           cancel: Optional[list] = None, include_habits: bool = True) -> ToolOut:
    snap = ctx.snap()
    if extra_events:
        snap = dataclasses.replace(snap, events=snap.events + extra_events)
    if extra_items:
        snap = dataclasses.replace(snap, items=snap.items + extra_items)
    if cancel:
        exc = {k: set(v) for k, v in snap.exceptions.items()}
        for event_id, day in cancel:
            exc.setdefault(event_id, set()).add(day)
        snap = dataclasses.replace(snap, exceptions=exc)
    res = planner.plan_range(snap, parse_date(start), days, include_habits=include_habits)
    total = sum(b["minutes"] for b in res.blocks)
    return ToolOut(res, f"الخطة فيها {len(res.blocks)} فترة ({total} دقيقة) ومتبقي {len(res.unscheduled)} مهمة من غير وقت",
                   f"Plan has {len(res.blocks)} blocks ({total} min); {len(res.unscheduled)} items could not be scheduled")


@tool("risk.assess", "tasks")
def t_risk(ctx: Ctx) -> ToolOut:
    prob = False
    if ctx.settings().get("perm_academic", 1):
        try:
            svc = AcademicService(ctx.conn)
            if svc.profile(ctx.uid)["program_code"]:
                prob = svc.advisor.standing(svc.student(ctx.uid)).dismissal.on_probation
        except AcademicError:
            pass
    r = risk_mod.assess_risk(ctx.snap(), None, prob)
    return ToolOut(r, f"مستوى الخطر {r['level']} ({r['score']}/100) من {len(r['factors'])} عامل", f"Risk level {r['level']} ({r['score']}/100) from {len(r['factors'])} factors")


@tool("pace.reflection", "tasks")
def t_reflection(ctx: Ctx) -> ToolOut:
    r = planner.reflection(ctx.snap())
    return ToolOut(r, f"معامل سرعتك {r['global']['factor']} من {r['global']['samples']} مهمة", f"Your pace factor is {r['global']['factor']} from {r['global']['samples']} finished tasks")


@tool("habits.list", "habits")
def t_habits(ctx: Ctx) -> ToolOut:
    hs = [h for h in ctx.snap().habits if h["active"]]
    return ToolOut(hs, f"{len(hs)} عادة نشطة", f"{len(hs)} active habits")


@tool("habits.find", "habits")
def t_find_habit(ctx: Ctx, title: str) -> ToolOut:
    hits = [h for h in ctx.snap().habits if similarity(title, h["name"]) >= 0.5]
    return ToolOut(hits, f"{len(hits)} عادة مطابقة", f"{len(hits)} matching habits")


@tool("habits.adherence", "habits")
def t_adherence(ctx: Ctx) -> ToolOut:
    a = planner.habit_adherence(ctx.snap())
    return ToolOut(a, f"التزام {len(a)} عادة خلال 14 يوم", f"Adherence for {len(a)} habits over 14 days")


# ---------------------------------------------------------------------------------- academic
@tool("academic.overview", "academic")
def t_overview(ctx: Ctx) -> ToolOut:
    o = AcademicService(ctx.conn).overview(ctx.uid, ctx.lang)
    return ToolOut(o, "قريت الموقف الأكاديمي", "Read the academic standing")


@tool("academic.scenarios", "academic")
def t_scenarios(ctx: Ctx, summer: bool = False) -> ToolOut:
    s = AcademicService(ctx.conn).scenarios(ctx.uid, ctx.lang, summer=summer)
    return ToolOut(s, f"جهزت {len(s['scenarios'])} سيناريوهات للفصل الجاي", f"Built {len(s['scenarios'])} scenarios for next term")


@tool("academic.validate", "academic")
def t_validate(ctx: Ctx, codes: list) -> ToolOut:
    v = AcademicService(ctx.conn).validate(ctx.uid, codes, ctx.lang)
    return ToolOut(v, f"فحصت القائمة: {len(v['violations'])} ملاحظة", f"Checked the list: {len(v['violations'])} findings")


@tool("academic.prereq", "academic")
def t_prereq(ctx: Ctx, code: str) -> ToolOut:
    p = AcademicService(ctx.conn).prereq(ctx.uid, code, ctx.lang)
    return ToolOut(p, f"متطلبات {code}: ناقص {len(p['missing'])}", f"Prerequisites of {code}: {len(p['missing'])} missing")


# ---------------------------------------------------------------------------------- projects
@tool("projects.list", "projects")
def t_projects(ctx: Ctx) -> ToolOut:
    ps = team_db.list_projects(ctx.conn, ctx.uid, ctx.now)
    return ToolOut(ps, f"أنت عضو في {len(ps)} مشروع", f"You are a member of {len(ps)} projects")


@tool("projects.summary", "projects")
def t_psummary(ctx: Ctx, project_id: int) -> ToolOut:
    s = team_db.project_summary(ctx.conn, project_id, ctx.uid, ctx.now)
    return ToolOut(s, f"ملخص مشروع {s['name']}", f"Summary of project {s['name']}")


@tool("projects.split", "projects")
def t_split(ctx: Ctx, project_id: int) -> ToolOut:
    p = team_db.require_owner(ctx.conn, project_id, ctx.uid)
    res = split_project(p["name"], p["description"] or "", p["requirements"] or "", parse_dt(p["deadline"]), ctx.now, ctx.lang)
    return ToolOut(res, f"قسمت المشروع (نوع {res['type']}) لـ {len(res['tasks'])} مهمة", f"Split the project ({res['type']}) into {len(res['tasks'])} tasks")


@tool("projects.allocate", "projects")
def t_allocate(ctx: Ctx, project_id: int) -> ToolOut:
    team_db.require_member(ctx.conn, project_id, ctx.uid)
    a = team_db.propose_allocation(ctx.conn, project_id, ctx.now)
    return ToolOut(a, f"اقترحت توزيع {len(a['changes'])} مهمة على الأعضاء", f"Proposed an allocation of {len(a['changes'])} tasks")


@tool("projects.rebalance", "projects")
def t_rebalance(ctx: Ctx, project_id: int) -> ToolOut:
    team_db.require_member(ctx.conn, project_id, ctx.uid)
    a = team_db.propose_rebalance(ctx.conn, project_id, ctx.now)
    return ToolOut(a, f"اقترحت نقل {len(a['changes'])} مهمة لتخفيف الحمل", f"Proposed moving {len(a['changes'])} tasks to ease the load")
