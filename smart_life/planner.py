"""Daily planner: priorities, pace (self-reflection), study sessions and day/week plans.

Everything here is deterministic code. The AI agents call it as a tool and explain the result.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Optional

from .calendar_svc import CLASS_KINDS, HIGH_STAKES, free_intervals, occurrences
from .snapshot import Snapshot
from .timeutil import at, daterange, fmt_date, fmt_dt, hm_to_min, minutes_between, parse_dt, round_up

BLOCK_MAX = 90  # longest focus block, minutes
BREAK = 10
MIN_BLOCK = 25
REVIEW_NEED = {"quiz": 120, "exam": 360}  # minutes of revision before a quiz / exam
HABIT_DEFAULT_TIME = {"exercise": "17:30", "reading": "21:00", "personal": "19:00", "study": "16:00"}


# ---------------------------------------------------------------------------------- pace
@dataclass(frozen=True)
class Pace:
    factor: float  # multiply the student's own estimates by this
    samples: int
    scope: str  # "course" | "global" | "default"


def compute_pace(done_items: list[dict], course_code: Optional[str] = None) -> Pace:
    """How long tasks really take compared with the estimate (median ratio, shrunk toward 1.0)."""

    def ratios(items: list[dict]) -> list[float]:
        return [i["actual_minutes"] / i["est"] for i in items if i["est"] > 0 and (i["actual_minutes"] or 0) > 0]

    scope = "global"
    rs = ratios(done_items)
    if course_code:
        by_course = ratios([i for i in done_items if i.get("course_code") == course_code])
        if len(by_course) >= 3:
            rs, scope = by_course, "course"
    if not rs:
        return Pace(1.0, 0, "default")
    n = len(rs)
    factor = (n * statistics.median(rs) + 3 * 1.0) / (n + 3)
    return Pace(round(min(2.5, max(0.6, factor)), 2), n, scope)


# ---------------------------------------------------------------------------------- priority
def priority_score(item: dict, now: datetime) -> float:
    """Higher = more urgent. Urgency from the deadline plus the student's own priority."""
    due = item.get("due")
    if due is None:
        urgency = 10.0
    else:
        hours = (due - now).total_seconds() / 3600
        urgency = 100 if hours < 0 else 80 if hours <= 24 else 60 if hours <= 48 else 35 if hours <= 24 * 7 else 15
    weight = {1: 30, 2: 15, 3: 5}.get(item.get("priority", 2), 15)
    return urgency + weight


# ---------------------------------------------------------------------------------- windows
def waking_window(settings: dict, habits: list[dict]) -> tuple[int, int]:
    """Minutes-from-midnight window in which the planner may place work.

    An active 'sleep' habit with a preferred time defines the end of the day and, with its duration,
    the start of the next one; otherwise the day_start / day_end settings are used.
    """
    start, end = hm_to_min(settings["day_start"]), hm_to_min(settings["day_end"])
    for h in habits:
        if h["category"] == "sleep" and h["active"] and h.get("preferred_time"):
            bed = hm_to_min(h["preferred_time"])
            if bed >= 18 * 60:
                end = bed
                wake = (bed + h["duration_min"]) % (24 * 60)
                if wake < 12 * 60:
                    start = wake
    return start, max(end, start + 60)


def habit_days(h: dict) -> set[int]:
    return {int(x) for x in (h.get("days") or "").split(",") if x.strip().isdigit()}


def habit_due_on(h: dict, d: date) -> bool:
    return bool(h["active"]) and d.isoweekday() in habit_days(h)


# ---------------------------------------------------------------------------------- planning
@dataclass
class PlanResult:
    blocks: list[dict] = field(default_factory=list)
    unscheduled: list[dict] = field(default_factory=list)
    adjustments: list[dict] = field(default_factory=list)
    utilization: dict[str, dict] = field(default_factory=dict)
    pace: Optional[Pace] = None

    def to_dict(self) -> dict:
        return {
            "blocks": self.blocks, "unscheduled": self.unscheduled, "adjustments": self.adjustments,
            "utilization": self.utilization,
            "pace": None if self.pace is None else {"factor": self.pace.factor, "samples": self.pace.samples, "scope": self.pace.scope},
        }


def review_items(occs: list[dict], now: datetime, global_pace: Pace) -> list[dict]:
    """Pseudo work items: revision time before every upcoming quiz / exam."""
    items = []
    boost = min(1.5, max(1.0, global_pace.factor))
    for o in occs:
        start = parse_dt(o["start_at"])
        if o["kind"] in HIGH_STAKES and start > now and not o["cancelled"]:
            need = int(REVIEW_NEED[o["kind"]] * boost)
            items.append({
                "key": f"r{o['event_id']}@{o['date']}", "ref_type": "event", "ref_id": o["event_id"],
                "title": o["title"], "due": start, "due_at": fmt_dt(start), "est": need, "priority": 1,
                "status": "todo", "course_code": o["course_code"], "kind": "review", "event_kind": o["kind"],
                "project_id": None, "project_name": None,
            })
    return items


def plan_range(snap: Snapshot, start: date, days: int, *, include_habits: bool = True) -> PlanResult:
    now = snap.now
    settings = snap.settings
    ws_min, we_min = waking_window(settings, snap.habits)
    horizon_start, horizon_end = at(start, 0), at(start, 0) + timedelta(days=days)
    occs = occurrences(snap.events, snap.exceptions, horizon_start, horizon_end)
    global_pace = compute_pace(snap.done_items)
    done_minutes = snap.done_block_minutes()

    items = [dict(i) for i in snap.items if i["status"] != "done"] + review_items(occs, now, global_pace)
    remaining: dict[str, int] = {}
    for it in items:
        pace = global_pace if it.get("kind") == "review" else compute_pace(snap.done_items, it.get("course_code"))
        need = math.ceil(it["est"] * pace.factor) if it.get("kind") != "review" else it["est"]
        remaining[it["key"]] = max(0, need - done_minutes.get((it["ref_type"], it["ref_id"]), 0))

    result = PlanResult(pace=global_pace)
    habit_done = {(l["habit_id"], l["date"]) for l in snap.habit_logs if l["done"]}

    for d in daterange(start, days):
        window_start, window_end = at(d, ws_min), at(d, min(we_min, 24 * 60))
        if d == now.date():
            window_start = max(window_start, round_up(now, 15))
        day_key = fmt_date(d)
        day_occs = [o for o in occs if o["date"] == day_key]
        busy = [(parse_dt(o["start_at"]), parse_dt(o["end_at"])) for o in day_occs]
        fixed_minutes = sum(minutes_between(s, e) for s, e in busy)
        day_blocks: list[dict] = []

        # -- habits first: they are commitments the student chose
        if include_habits:
            high_stakes_near = any(
                o["kind"] in HIGH_STAKES and o["date"] in (day_key, fmt_date(d + timedelta(days=1))) for o in occs
            )
            for h in snap.habits:
                if h["category"] == "sleep" or not habit_due_on(h, d) or (h["id"], day_key) in habit_done:
                    continue
                free = free_intervals(window_start, window_end, busy)
                dur = h["duration_min"]
                if high_stakes_near and h["category"] in ("exercise", "personal", "reading") and dur > 30:
                    dur = max(15, dur // 2)
                    result.adjustments.append({"code": "HABIT_SHORTENED_FOR_EXAM", "habit_id": h["id"], "habit": h["name"], "date": day_key, "minutes": dur})
                pref = h.get("preferred_time") or HABIT_DEFAULT_TIME.get(h["category"])
                placed = _place_habit(free, at(d, hm_to_min(pref)) if pref else window_start, dur)
                if placed is None and dur > 30:
                    placed = _place_habit(free, at(d, hm_to_min(pref)) if pref else window_start, max(15, dur // 2))
                    if placed:
                        result.adjustments.append({"code": "HABIT_SHORTENED_NO_SLOT", "habit_id": h["id"], "habit": h["name"], "date": day_key, "minutes": minutes_between(*placed)})
                if placed is None:
                    result.adjustments.append({"code": "HABIT_SKIPPED_NO_SLOT", "habit_id": h["id"], "habit": h["name"], "date": day_key})
                    continue
                if h.get("preferred_time") and placed[0] != at(d, hm_to_min(h["preferred_time"])):
                    result.adjustments.append({"code": "HABIT_MOVED", "habit_id": h["id"], "habit": h["name"], "date": day_key,
                                               "from": h["preferred_time"], "to": placed[0].strftime("%H:%M")})
                busy.append(placed)
                fixed_minutes += minutes_between(*placed)
                day_blocks.append(_block(day_key, placed, "habit", "habit", h["id"], h["name"], {"code": "HABIT"}))

        # -- tasks and revision, most urgent first
        free = free_intervals(window_start, window_end, busy)
        capacity = sum(minutes_between(s, e) for s, e in free)
        focus_left = settings["max_focus_minutes"]
        scheduled = 0
        for it in sorted(items, key=lambda i: (-priority_score(i, now), i["due"] or datetime.max)):
            rem = remaining[it["key"]]
            if rem <= 0 or focus_left <= 0:
                continue
            due = it["due"]
            limit_end: Optional[datetime] = None
            if due is not None and due < at(d, 0):
                quota, reason = rem, {"code": "OVERDUE"}
            elif due is not None:
                days_left = (due.date() - d).days + 1
                quota = rem if days_left <= 1 else math.ceil(rem / days_left)
                quota = min(rem, max(quota, 30))
                reason = {"code": "DUE_TODAY" if days_left <= 1 else "SPREAD", "days_left": days_left}
                if due.date() == d:
                    limit_end = due
            else:
                quota, reason = min(rem, 60), {"code": "NO_DEADLINE"}
            kind = "review" if it.get("kind") == "review" else "task"
            title = it["title"] if kind == "task" else it["title"]
            taken, free = _fit(free, quota, limit_end, focus_left)
            for s, e in taken:
                day_blocks.append(_block(day_key, (s, e), kind, it["ref_type"], it["ref_id"], title,
                                         {**reason, "course_code": it.get("course_code"), "event_kind": it.get("event_kind"),
                                          "project": it.get("project_name")}))
                m = minutes_between(s, e)
                remaining[it["key"]] -= m
                focus_left -= m
                scheduled += m

        day_blocks.sort(key=lambda b: b["start_at"])
        result.blocks.extend(day_blocks)
        result.utilization[day_key] = {
            "fixed_minutes": fixed_minutes, "capacity_minutes": min(capacity, settings["max_focus_minutes"]),
            "scheduled_minutes": scheduled,
            "ratio": round(scheduled / max(1, min(capacity, settings["max_focus_minutes"])), 2) if capacity else (1.0 if scheduled else 0.0),
            "class_minutes": sum(minutes_between(parse_dt(o["start_at"]), parse_dt(o["end_at"])) for o in day_occs if o["kind"] in CLASS_KINDS),
        }

    for it in items:
        left = remaining[it["key"]]
        if left > 0 and it["due"] is not None and it["due"] < horizon_end:
            result.unscheduled.append({
                "key": it["key"], "ref_type": it["ref_type"], "ref_id": it["ref_id"], "title": it["title"],
                "missing_minutes": left, "due_at": it["due_at"],
                "reason": "PAST_DUE" if it["due"] < now else "NO_CAPACITY", "kind": it.get("kind", "task"),
            })
    result.blocks.sort(key=lambda b: b["start_at"])
    return result


def _block(day: str, span: tuple[datetime, datetime], kind: str, ref_type: str, ref_id: int, title: str, reason: dict) -> dict:
    return {
        "date": day, "start_at": fmt_dt(span[0]), "end_at": fmt_dt(span[1]), "kind": kind,
        "ref_type": ref_type, "ref_id": ref_id, "title": title,
        "minutes": minutes_between(*span), "reason": {k: v for k, v in reason.items() if v is not None},
    }


def _place_habit(free: list[tuple[datetime, datetime]], preferred: datetime, minutes: int):
    """Closest placement to ``preferred`` (within 3 hours) that fits ``minutes``, or None."""
    best = None
    for s, e in free:
        if minutes_between(s, e) < minutes:
            continue
        start = min(max(preferred, s), e - timedelta(minutes=minutes))
        gap = abs(minutes_between(preferred, start))
        if gap <= 180 and (best is None or gap < best[0]):
            best = (gap, start)
    if best is None:
        return None
    return best[1], best[1] + timedelta(minutes=minutes)


def _fit(free: list[tuple[datetime, datetime]], quota: int, limit_end: Optional[datetime], focus_left: int):
    """Place up to ``quota`` minutes into the earliest free gaps in blocks of at most 90 minutes."""
    taken: list[tuple[datetime, datetime]] = []
    new_free: list[tuple[datetime, datetime]] = []
    quota = min(quota, focus_left)
    for s, e in free:
        if limit_end is not None:
            e_eff = min(e, limit_end)
        else:
            e_eff = e
        cursor = s
        while quota > 0 and minutes_between(cursor, e_eff) >= min(MIN_BLOCK, quota):
            m = min(BLOCK_MAX, quota, minutes_between(cursor, e_eff))
            taken.append((cursor, cursor + timedelta(minutes=m)))
            quota -= m
            cursor = cursor + timedelta(minutes=m + BREAK)
        if cursor < e:
            new_free.append((min(cursor, e), e))
        elif cursor >= e:
            pass
    return taken, [(s, e) for s, e in new_free if minutes_between(s, e) > 0]


# ---------------------------------------------------------------------------------- reflection
def habit_adherence(snap: Snapshot, days: int = 14) -> list[dict]:
    """Per active habit: planned sessions vs done sessions over the last ``days`` days."""
    out = []
    today = snap.now.date()
    for h in snap.habits:
        if not h["active"]:
            continue
        first = max(today - timedelta(days=days - 1), parse_dt(h["created_at"]).date()) if h.get("created_at") else today - timedelta(days=days - 1)
        planned = sum(1 for d in daterange(first, (today - first).days + 1) if habit_due_on(h, d))
        done = sum(1 for l in snap.habit_logs if l["habit_id"] == h["id"] and l["done"]
                   and first.isoformat() <= l["date"] <= today.isoformat())
        out.append({"habit_id": h["id"], "name": h["name"], "category": h["category"], "planned": planned,
                    "done": min(done, planned) if planned else done, "rate": round(done / planned, 2) if planned else None})
    return out


def reflection(snap: Snapshot) -> dict:
    """What the system has learned about this student: pace per course and habit adherence."""
    glob = compute_pace(snap.done_items)
    courses = sorted({i["course_code"] for i in snap.done_items if i.get("course_code")})
    per_course = {c: compute_pace(snap.done_items, c) for c in courses}
    return {
        "global": {"factor": glob.factor, "samples": glob.samples},
        "courses": {c: {"factor": p.factor, "samples": p.samples, "scope": p.scope} for c, p in per_course.items() if p.scope == "course"},
        "habits": habit_adherence(snap),
    }
