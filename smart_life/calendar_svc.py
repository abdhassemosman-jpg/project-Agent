"""Calendar maths: expand recurring events, detect conflicts, find free time. Pure functions."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Iterable, Sequence

from .timeutil import fmt_date, fmt_dt, overlap_minutes, parse_date, parse_dt

EVENT_KINDS = ("lecture", "section", "lab", "quiz", "exam", "personal", "other")
CLASS_KINDS = ("lecture", "section", "lab")
HIGH_STAKES = ("quiz", "exam")
DEFAULT_REPEAT_WEEKS = 16


def occurrences(
    events: Iterable[dict],
    exceptions: dict[int, set[str]],
    start: datetime,
    end: datetime,
    include_cancelled: bool = False,
) -> list[dict]:
    """Concrete occurrences of ``events`` overlapping [start, end), sorted by start."""
    out: list[dict] = []
    for ev in events:
        ev_start, ev_end = parse_dt(ev["start_at"]), parse_dt(ev["end_at"])
        duration = ev_end - ev_start
        skipped = exceptions.get(ev["id"], set())
        if ev.get("repeat") == "weekly":
            until = parse_date(ev["repeat_until"]) if ev.get("repeat_until") else ev_start.date() + timedelta(weeks=DEFAULT_REPEAT_WEEKS)
            first = ev_start.date()
            # jump close to the window instead of walking every week from the beginning
            lead = (start.date() - first).days // 7 - 1
            d = first + timedelta(weeks=max(0, lead))
            while d <= until and d <= end.date():
                s = datetime.combine(d, ev_start.time())
                if s + duration > start and s < end:
                    out.append(_occ(ev, s, s + duration, True, fmt_date(d) in skipped))
                d += timedelta(weeks=1)
        elif ev_start < end and ev_end > start:
            out.append(_occ(ev, ev_start, ev_end, False, fmt_date(ev_start.date()) in skipped))
    if not include_cancelled:
        out = [o for o in out if not o["cancelled"]]
    out.sort(key=lambda o: (o["start_at"], o["end_at"]))
    return out


def _occ(ev: dict, s: datetime, e: datetime, recurring: bool, cancelled: bool) -> dict:
    return {
        "event_id": ev["id"],
        "key": f"{ev['id']}@{fmt_date(s.date())}",
        "date": fmt_date(s.date()),
        "start_at": fmt_dt(s),
        "end_at": fmt_dt(e),
        "title": ev["title"],
        "kind": ev["kind"],
        "course_code": ev.get("course_code"),
        "location": ev.get("location"),
        "notes": ev.get("notes"),
        "recurring": recurring,
        "cancelled": cancelled,
    }


def find_conflicts(occs: Sequence[dict]) -> list[dict]:
    """Pairs of (non-cancelled) occurrences that overlap in time."""
    live = sorted((o for o in occs if not o.get("cancelled")), key=lambda o: o["start_at"])
    conflicts = []
    for i, a in enumerate(live):
        a_s, a_e = parse_dt(a["start_at"]), parse_dt(a["end_at"])
        for b in live[i + 1:]:
            b_s = parse_dt(b["start_at"])
            if b_s >= a_e:
                break
            minutes = overlap_minutes(a_s, a_e, b_s, parse_dt(b["end_at"]))
            if minutes > 0:
                conflicts.append({"a": a["key"], "b": b["key"], "minutes": minutes,
                                  "a_title": a["title"], "b_title": b["title"], "date": a["date"]})
    return conflicts


def merge_intervals(intervals: Iterable[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    merged: list[tuple[datetime, datetime]] = []
    for s, e in sorted(intervals):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def free_intervals(window_start: datetime, window_end: datetime, busy: Iterable[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    """Gaps inside the window that are not covered by ``busy``."""
    free: list[tuple[datetime, datetime]] = []
    cursor = window_start
    for s, e in merge_intervals((max(s, window_start), min(e, window_end)) for s, e in busy if e > window_start and s < window_end):
        if s > cursor:
            free.append((cursor, s))
        cursor = max(cursor, e)
    if cursor < window_end:
        free.append((cursor, window_end))
    return free
