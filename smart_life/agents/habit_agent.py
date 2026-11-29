"""Habit agent: builds habits around the calendar, reviews the planner's habit changes, summarises the week."""

from __future__ import annotations

from datetime import timedelta

from ..planner import HABIT_DEFAULT_TIME
from ..timeutil import at, fmt_dt, hm_to_min, min_to_hm, parse_dt
from .common import ask, clean_title, plan_note
from .core import Ctx, Draft, Result, call
from .nlu import HABIT_CATS, W, normalize

A = "habit"
DAY_AR = {1: "الاثنين", 2: "الثلاثاء", 3: "الأربعاء", 4: "الخميس", 5: "الجمعة", 6: "السبت", 7: "الأحد"}
DAY_EN = {1: "Mon", 2: "Tue", 3: "Wed", 4: "Thu", 5: "Fri", 6: "Sat", 7: "Sun"}


def handle(ctx: Ctx, intent: str, e: dict, raw: str) -> Result:
    l = ctx.l
    n = normalize(raw)
    name = e.get("title") or clean_title(raw, W["habit"], W["add"], ("كل", "يوميا", "عاوز", "عايز", "اتعود", "اواظب", "ع", "علي", "على", "start", "build", "daily", "everyday", "every", "day"))
    if not name:
        text, aw = ask(ctx, A, "habit_add", e, "title", "إيه العادة اللي عاوز تبنيها؟ (مثلًا: رياضة، قراءة، نوم بدري)", "Which habit do you want to build? (e.g. exercise, reading, early sleep)")
        return Result(text, awaiting=aw, agent=A)
    category = next((c for c, ws in HABIT_CATS if any(w in n for w in ws)), "personal")
    days = e.get("weekdays") or [1, 2, 3, 4, 5, 6, 7]
    dur = int(e.get("duration") or (480 if category == "sleep" else 30))
    time = e.get("time") or HABIT_DEFAULT_TIME.get(category) or "19:00"
    ctx.step(A, "thought", f"هبني عادة «{name}» وأتأكد إن ميعادها مش بيتعارض مع محاضراتك", f"I will build the habit “{name}” and check its time does not clash with your classes")
    occs = call(ctx, A, "calendar.occurrences", start=fmt_dt(at(ctx.now.date(), 0)), end=fmt_dt(at(ctx.now.date(), 0) + timedelta(days=14)))
    busy = {}
    for o in occs:
        d = parse_dt(o["start_at"])
        busy.setdefault(d.isoweekday(), []).append((hm_to_min(d.strftime("%H:%M")), hm_to_min(parse_dt(o["end_at"]).strftime("%H:%M"))))

    def clashes(start_min: int) -> int:
        return sum(1 for d in days for s, e2 in busy.get(d, []) if start_min < e2 and s < start_min + dur)

    start_min = hm_to_min(time)
    moved = False
    if category != "sleep" and clashes(start_min):
        for shift in range(30, 5 * 60 + 1, 30):
            for cand in (start_min + shift, start_min - shift):
                if 6 * 60 <= cand and cand + dur <= 23 * 60 and not clashes(cand):
                    start_min, moved = cand, True
                    break
            if moved:
                break
    lines = [l(f"هضيف عادة «{name}» ({l.duration(dur)}) الساعة {min_to_hm(start_min)} في {'كل يوم' if len(days) == 7 else '، '.join(DAY_AR[d] for d in days)}.",
               f"I will add the habit “{name}” ({l.duration(dur)}) at {min_to_hm(start_min)} on {'every day' if len(days) == 7 else ', '.join(DAY_EN[d] for d in days)}.")]
    if moved:
        lines.append(l(f"غيّرت الوقت من {time} لـ {min_to_hm(start_min)} عشان ميتعارضش مع محاضراتك.", f"I changed the time from {time} to {min_to_hm(start_min)} to avoid your classes."))
    elif category != "sleep" and clashes(start_min):
        lines.append(l("تنبيه: الميعاد ده بيتعارض مع شغلك في بعض الأيام ومالقيتش بديل قريب. المخطط هيقصّرها أو ينقلها وقت الحاجة.", "Note: this time overlaps your classes on some days and no nearby slot was free; the planner will shorten or move it when needed."))
    args = {"name": name, "category": category, "days": days, "preferred_time": min_to_hm(start_min), "duration_min": dur}
    return Result("\n".join(lines), [Draft(l("إضافة عادة", "Add a habit"), f"{name} — {min_to_hm(start_min)}", [{"type": "habit.create", "args": args}])], agent=A)


def review_plan(ctx: Ctx, adjustments: list[dict]) -> list[str]:
    """Answer the planner: accept the habit changes, or protect habits the student is already struggling with."""
    ad = {a["habit_id"]: a for a in call(ctx, A, "habits.adherence")}
    notes = plan_note(ctx.l, [])
    protect = []
    for a in adjustments:
        s = ad.get(a.get("habit_id"))
        if s and s["planned"] >= 5 and s["rate"] is not None and s["rate"] < 0.4:
            protect.append(a["habit"])
    if protect:
        names = "، ".join(sorted(set(protect)))
        ctx.step(A, "decision", f"التزامك بـ{names} ضعيف أصلًا، فاقترح نحافظ على ميعاده", f"Your adherence to {names} is already low, so I suggest protecting its slot", to="planner")
        notes.append(ctx.l(f"رأي وكيل العادات: التزامك بـ«{names}» ضعيف، يفضل متتأجلش وتحاول تلتزم بيها.", f"Habit agent: your adherence to “{names}” is low; try to keep it rather than letting it slip."))
    else:
        ctx.step(A, "decision", "مفيش مشكلة في تعديل العادات دي", "The habit changes are acceptable", to="planner")
    return notes


def weekly(ctx: Ctx) -> list[str]:
    l = ctx.l
    ad = call(ctx, A, "habits.adherence")
    if not ad:
        return [l("• مفيش عادات مسجلة لسه.", "• No habits recorded yet.")]
    lines = [l("• التزامك بالعادات (آخر 14 يوم):", "• Habit adherence (last 14 days):")]
    for a in ad:
        if a["rate"] is None:
            continue
        lines.append(l(f"   – {a['name']}: {a['done']} من {a['planned']} ({round(a['rate'] * 100)}%)", f"   – {a['name']}: {a['done']} of {a['planned']} ({round(a['rate'] * 100)}%)"))
    return lines
