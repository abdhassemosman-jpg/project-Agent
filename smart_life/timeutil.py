"""Date/time helpers. All datetimes are naive local wall-clock times of the university's timezone."""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone

DT_FMT = "%Y-%m-%dT%H:%M"
D_FMT = "%Y-%m-%d"


def now_local() -> datetime:
    """Current local time (naive). ``APP_FAKE_NOW`` pins the clock for tests and demos."""
    fake = os.environ.get("APP_FAKE_NOW")
    if fake:
        return parse_dt(fake)
    tzname = os.environ.get("APP_TZ", "Africa/Cairo")
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo(tzname)).replace(tzinfo=None, second=0, microsecond=0)
    except Exception:  # tzdata missing (e.g. some Windows hosts): fall back to UTC+2
        return datetime.now(timezone(timedelta(hours=2))).replace(tzinfo=None, second=0, microsecond=0)


def parse_dt(s: str) -> datetime:
    s = s.strip().replace(" ", "T")
    for fmt in (DT_FMT, "%Y-%m-%dT%H:%M:%S", D_FMT):
        try:
            return datetime.strptime(s[:19] if len(s) > 16 else s, fmt)
        except ValueError:
            continue
    raise ValueError(f"bad datetime {s!r}")


def fmt_dt(d: datetime) -> str:
    return d.strftime(DT_FMT)


def parse_date(s: str) -> date:
    return datetime.strptime(s[:10], D_FMT).date()


def fmt_date(d: date) -> str:
    return d.strftime(D_FMT)


def hm_to_min(hm: str) -> int:
    h, m = hm.split(":")[:2]
    return int(h) * 60 + int(m)


def min_to_hm(minutes: int) -> str:
    minutes %= 24 * 60
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def at(d: date, minutes: int) -> datetime:
    return datetime(d.year, d.month, d.day) + timedelta(minutes=minutes)


def minutes_between(a: datetime, b: datetime) -> int:
    return int((b - a).total_seconds() // 60)


def overlap_minutes(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> int:
    return max(0, minutes_between(max(a_start, b_start), min(a_end, b_end)))


def daterange(start: date, days: int):
    for i in range(days):
        yield start + timedelta(days=i)


def round_up(d: datetime, step: int = 15) -> datetime:
    extra = (d.minute % step)
    d = d.replace(second=0, microsecond=0)
    return d if extra == 0 else d + timedelta(minutes=step - extra)


def week_start(d: date) -> date:
    """Saturday-based week (Egyptian academic week)."""
    return d - timedelta(days=(d.weekday() - 5) % 7)
