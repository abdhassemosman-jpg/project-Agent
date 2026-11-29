"""Shared helpers for the specialist agents."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Optional

from ..texts import L
from ..timeutil import at, fmt_dt, parse_date, parse_dt
from .core import Ctx
from .nlu import W, extract_title, normalize

DEFAULT_MINUTES = {"lecture": 90, "section": 90, "lab": 120, "quiz": 45, "exam": 120, "personal": 60, "other": 60}
_CUT = re.compile(r"\s+(?:و\s*)?(?:عاوز|عايز|محتاج|اذاكر|هذاكر|وعاوز|وعايز|ومحتاج|and i want|and i need|help me|ساعدني)\b.*$", re.I)


def cut_tail(raw: str) -> str:
    return _CUT.sub("", normalize(raw))


def clean_title(raw: str, *drop_groups: tuple[str, ...]) -> str:
    drop: tuple[str, ...] = tuple(w for g in drop_groups for w in g)
    return extract_title(cut_tail(raw), drop)


def target_date(e: dict, today: date, default: Optional[date] = None) -> Optional[date]:
    if e.get("date"):
        return parse_date(e["date"])
    return default


def when_text(l: L, dt: datetime) -> str:
    return f"{l.date(dt.date())} {l.time(dt)}"


def due_text(l: L, due: Optional[datetime], now: datetime) -> str:
    if due is None:
        return l("من غير ميعاد", "no deadline")
    if due < now:
        return l(f"متأخرة من {l.date(due.date())}", f"overdue since {l.date(due.date())}")
    return l(f"موعدها {l.date(due.date())} {l.time(due)}", f"due {l.date(due.date())} {l.time(due)}")


def blocks_text(l: L, blocks: list[dict], limit: int = 8) -> str:
    lines = []
    for b in blocks[:limit]:
        s, e = parse_dt(b["start_at"]), parse_dt(b["end_at"])
        lines.append(f"• {l.date(s.date())} {l.time(s)}–{l.time(e)}  {b['title']}")
    if len(blocks) > limit:
        lines.append(l(f"… و{len(blocks) - limit} فترة كمان", f"… and {len(blocks) - limit} more blocks"))
    return "\n".join(lines)


def plan_note(l: L, adjustments: list[dict]) -> list[str]:
    out = []
    for a in adjustments:
        c = a["code"]
        if c == "HABIT_SHORTENED_FOR_EXAM":
            out.append(l(f"قصّرت «{a['habit']}» إلى {a['minutes']} دقيقة يوم {a['date']} لأن عندك امتحان أو كويز قريب",
                         f"Shortened “{a['habit']}” to {a['minutes']} min on {a['date']} because a quiz or exam is close"))
        elif c == "HABIT_SHORTENED_NO_SLOT":
            out.append(l(f"قصّرت «{a['habit']}» إلى {a['minutes']} دقيقة يوم {a['date']} لعدم وجود وقت كامل",
                         f"Shortened “{a['habit']}” to {a['minutes']} min on {a['date']}: no full slot was free"))
        elif c == "HABIT_MOVED":
            out.append(l(f"نقلت «{a['habit']}» من {a['from']} إلى {a['to']} يوم {a['date']}", f"Moved “{a['habit']}” from {a['from']} to {a['to']} on {a['date']}"))
        elif c == "HABIT_SKIPPED_NO_SLOT":
            out.append(l(f"مفيش وقت لـ«{a['habit']}» يوم {a['date']} فهتتخطى", f"No time for “{a['habit']}” on {a['date']}; skipped that day"))
    return out


def ask(ctx: Ctx, agent: str, intent: str, entities: dict, need: str, ar: str, en: str, **extra) -> tuple[str, dict]:
    ctx.step(agent, "question", ar, en, need=need)
    return ctx.l(ar, en), {"intent": intent, "entities": entities, "need": need, **extra}


def end_of(d: date, minutes: int = 23 * 60) -> str:
    return fmt_dt(at(d, minutes))
