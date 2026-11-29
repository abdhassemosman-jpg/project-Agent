"""Planner agent: priorities, day plans, study plans before quizzes/exams, re-planning, events and tasks."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from ..planner import priority_score
from ..risk import risk_text
from ..timeutil import at, fmt_date, fmt_dt, parse_dt
from . import habit_agent
from .common import DEFAULT_MINUTES, ask, blocks_text, clean_title, due_text, end_of, plan_note, target_date, when_text
from .core import Ctx, Draft, PermissionOff, Result, call
from .nlu import W, normalize
from .tools import similarity

A = "planner"
KIND_DROP = tuple(w for ws in (W["quiz"], W["exam"], W["classword"], W["event"]) for w in ws)


def handle(ctx: Ctx, intent: str, e: dict, raw: str) -> Result:
    fn = {
        "today_priorities": _priorities, "plan_day": _plan_day, "quiz_study_plan": _study_plan,
        "lecture_cancelled": _cancelled, "add_task": lambda c, x, r: _add_task(c, x, r, False),
        "urgent_task": lambda c, x, r: _add_task(c, x, r, True), "add_event": _add_event,
        "conflicts": _conflicts, "risk": _risk, "weekly_summary": _weekly, "delete": _delete,
    }[intent]
    try:
        return fn(ctx, e, raw)
    except PermissionOff as p:
        l = ctx.l
        return Result(l(f"صلاحية «{p.code}» مقفولة للمساعد في الإعدادات، فمقدرش أشتغل على الطلب ده. افتحها من الإعدادات لو عاوز.",
                        f"The “{p.code}” permission is off for the assistant in Settings, so I cannot do this. Turn it on there if you want."), agent=A)


# ---------------------------------------------------------------------------------- helpers
def _today(ctx: Ctx) -> date:
    return ctx.now.date()


def _day_plan_draft(ctx: Ctx, plan, start: date, days: int, title: str, summary: str, remap: dict | None = None, extra: list | None = None) -> Draft:
    args = {"start": fmt_date(start), "days": days, "blocks": plan.blocks}
    if remap:
        args["remap"] = remap
    return Draft(title, summary, (extra or []) + [{"type": "plan.apply", "args": args}], preview={"blocks": plan.blocks, "adjustments": plan.adjustments})


# ---------------------------------------------------------------------------------- intents
def _priorities(ctx: Ctx, e: dict, raw: str) -> Result:
    l = ctx.l
    ctx.step(A, "thought", "هرتب مهامك المفتوحة حسب الميعاد والأولوية، وبعدين أشوف يومك فيه وقت إزاي", "I will rank your open work by deadline and priority, then see how your day fits it")
    items = call(ctx, A, "tasks.list_open")
    ranked = sorted(items, key=lambda i: -priority_score(i, ctx.now))[:5]
    plan = call(ctx, A, "plan.compute", start=fmt_date(_today(ctx)), days=1)
    pace = call(ctx, A, "pace.reflection")
    risk = call(ctx, A, "risk.assess")
    if not ranked:
        return Result(l("مفيش مهام مفتوحة دلوقتي. استغل الفرصة وأضف اللي عندك أو ريّح شوية.", "You have no open tasks right now. Add what is coming or take a break."), agent=A)
    lines = [l("أهم حاجات النهارده بالترتيب:", "Your top priorities, in order:")]
    for n, it in enumerate(ranked, 1):
        why = l("متأخرة", "overdue") if it["due"] and it["due"] < ctx.now else l("موعدها قرّب", "due soon") if it["due"] and it["due"] - ctx.now <= timedelta(hours=48) else l("حسب أولويتك", "by your priority")
        lines.append(f"{n}. {it['title']} — {due_text(l, it['due'], ctx.now)} ({why})")
    today_blocks = [b for b in plan.blocks if b["date"] == fmt_date(_today(ctx))]
    if today_blocks:
        lines += ["", l("وده ترتيب يومك المقترح:", "Here is a suggested order for your day:"), blocks_text(l, today_blocks)]
    if pace["global"]["samples"] >= 3 and abs(pace["global"]["factor"] - 1) >= 0.1:
        lines.append(l(f"ملحوظة: بناءً على مهامك اللي خلصت، بتاخد وقت أكتر/أقل من تقديرك بمعامل {pace['global']['factor']}، وأنا بعدّل الخطة على كده.",
                       f"Note: from your finished tasks you take about {pace['global']['factor']}× your estimates; the plan already accounts for it."))
    if risk["level"] != "low":
        lines.append(l(f"تنبيه: مستوى الضغط {'عالي' if risk['level'] == 'high' else 'متوسط'}. اسألني «هل أنا في خطر؟» لتفاصيله.", f"Heads-up: pressure is {risk['level']}. Ask “am I at risk?” for details."))
    drafts = []
    if today_blocks:
        drafts.append(_day_plan_draft(ctx, plan, _today(ctx), 1, l("تثبيت خطة النهارده", "Save today's plan"),
                                      l(f"{len(today_blocks)} فترة في جدولك", f"{len(today_blocks)} blocks in your schedule")))
    return Result("\n".join(lines), drafts, {"priorities": [i["key"] for i in ranked]}, agent=A)


def _plan_day(ctx: Ctx, e: dict, raw: str) -> Result:
    l = ctx.l
    d = target_date(e, _today(ctx), _today(ctx))
    if d < _today(ctx):
        d = _today(ctx)
    ctx.step(A, "thought", f"هعمل جدول ليوم {l.date(d)} حول المواعيد الثابتة", f"I will plan {l.date(d)} around the fixed events")
    plan = call(ctx, A, "plan.compute", start=fmt_date(d), days=1)
    notes = _habit_review(ctx, plan)
    if not plan.blocks:
        return Result(l(f"{l.date(d)} فاضي من أي شغل مطلوب. تحب أضيف مهمة؟", f"{l.date(d)} has no scheduled work. Want to add a task?"), agent=A)
    text = [l(f"ده جدول {l.date(d)} المقترح:", f"Suggested plan for {l.date(d)}:"), blocks_text(l, plan.blocks, 14)] + plan_note(l, plan.adjustments) + notes
    if plan.unscheduled:
        text.append(l("مفيش وقت كفاية لـ: ", "Not enough time for: ") + "، ".join(u["title"] for u in plan.unscheduled[:3]))
    return Result("\n".join(text), [_day_plan_draft(ctx, plan, d, 1, l(f"تثبيت جدول {l.date(d)}", f"Save the plan for {l.date(d)}"),
                                                    l(f"{len(plan.blocks)} فترة", f"{len(plan.blocks)} blocks"))], agent=A)


def _habit_review(ctx: Ctx, plan) -> list[str]:
    if not plan.adjustments:
        return []
    ctx.send(A, "habit", "habit_conflicts", {"adjustments": len(plan.adjustments)},
             f"لقيت {len(plan.adjustments)} تعديل في العادات بسبب الجدول، رأيك يا وكيل العادات؟", f"The schedule forced {len(plan.adjustments)} habit changes. Habit agent, your view?")
    try:
        return habit_agent.review_plan(ctx, plan.adjustments)
    except PermissionOff:
        return []


def _study_plan(ctx: Ctx, e: dict, raw: str) -> Result:
    l = ctx.l
    kind = e.get("kind") or "quiz"
    if "date" not in e:
        text, aw = ask(ctx, A, "quiz_study_plan", e, "date", "إمتى ميعاد الـ" + l.kind(kind) + "؟ قولي اليوم (مثلًا: يوم الخميس أو 20/12).", f"When is the {l.kind(kind)}? Tell me the day (e.g. Thursday or 20/12).")
        return Result(text, awaiting=aw, agent=A)
    day = parse_date_str(e["date"])
    if day < _today(ctx):
        return Result(l("الميعاد ده عدّى. قولي ميعاد جاي.", "That date has passed. Give me an upcoming date."), agent=A)
    time = e.get("time", "10:00")
    h, m = map(int, time.split(":"))
    start = at(day, h * 60 + m)
    dur = e.get("end_time") and (int(e["end_time"][:2]) * 60 + int(e["end_time"][3:]) - (h * 60 + m)) or e.get("duration") or DEFAULT_MINUTES[kind]
    course = (e.get("courses") or [None])[0]
    label = clean_title(raw, KIND_DROP, W["study"], W["have"], W["add"]) or (course or "")
    title = f"{l.kind(kind)} {label}".strip() if label.lower() != (course or "").lower() else f"{l.kind(kind)} {course}"
    ctx.step(A, "thought", f"عندك {l.kind(kind)} يوم {l.date(day)}، فهشوف التقويم وأحجز مراجعة قبله", f"You have a {l.kind(kind)} on {l.date(day)}; I will check the calendar and reserve revision before it")
    found = call(ctx, A, "calendar.find_event", date=fmt_date(day), time=time, kind=kind, course=course, title=label or None)
    same = [o for o in found if o["kind"] == kind]
    new_event = None
    if same:
        ev_id, ev_title = same[0]["event_id"], same[0]["title"]
        extra_events = None
        ctx.step(A, "observation", f"الميعاد ده موجود بالفعل في تقويمك ({ev_title})", f"This is already in your calendar ({ev_title})")
    else:
        ev_id = -1
        new_event = {"kind": kind, "title": title, "course_code": course, "start_at": fmt_dt(start), "end_at": fmt_dt(start + timedelta(minutes=int(dur))),
                     "repeat": "none", "repeat_until": None, "location": None, "notes": None}
        extra_events = [{**new_event, "id": -1, "user_id": ctx.uid}]
    days = min(21, (day - _today(ctx)).days + 1)
    plan = call(ctx, A, "plan.compute", start=fmt_date(_today(ctx)), days=days, extra_events=extra_events)
    review = [b for b in plan.blocks if b["ref_type"] == "event" and b["ref_id"] == ev_id]
    notes = _habit_review(ctx, plan)
    short = [u for u in plan.unscheduled if u["ref_type"] == "event" and u["ref_id"] == ev_id]
    lines = [l(f"تمام. الـ{l.kind(kind)} يوم {l.date(day)} الساعة {l.time(start)}.", f"Got it: {l.kind(kind)} on {l.date(day)} at {l.time(start)}.")]
    if review:
        total = sum(b["minutes"] for b in review)
        lines += [l(f"حجزتلك {len(review)} جلسة مراجعة ({l.duration(total)}) قبله:", f"I reserved {len(review)} revision sessions ({l.duration(total)}) before it:"), blocks_text(l, review, 10)]
    if short:
        lines.append(l(f"تحذير: مفيش وقت كفاية، ناقص {l.duration(short[0]['missing_minutes'])} من المراجعة المطلوبة. فكر تأجل مهام أقل أهمية.",
                       f"Warning: not enough time; {l.duration(short[0]['missing_minutes'])} of revision is missing. Consider postponing lower-priority work."))
    lines += plan_note(l, plan.adjustments) + notes
    if new_event:
        clash = [o for o in call(ctx, A, "calendar.occurrences", start=new_event["start_at"], end=new_event["end_at"]) if o["kind"] != "personal"]
        if clash:
            lines.append(l(f"انتبه: الميعاد ده بيتعارض مع «{clash[0]['title']}».", f"Note: this overlaps with “{clash[0]['title']}”."))
    actions = [{"type": "event.create", "args": new_event}] if new_event else []
    draft = _day_plan_draft(ctx, plan, _today(ctx), days, l("خطة مذاكرة قبل " + l.kind(kind), f"Study plan before the {l.kind(kind)}"),
                            l(f"{'إضافة الميعاد + ' if new_event else ''}جدول من اليوم لحد {l.date(day)}", f"{'Add the event + ' if new_event else ''}schedule from today to {l.date(day)}"),
                            {"-1": 0} if new_event else None, actions)
    return Result("\n".join(lines), [draft], {"event_id": ev_id}, agent=A)


def parse_date_str(s: str) -> date:
    return date.fromisoformat(s)


def _cancelled(ctx: Ctx, e: dict, raw: str) -> Result:
    l = ctx.l
    d = target_date(e, _today(ctx), _today(ctx))
    label = clean_title(raw, KIND_DROP, W["cancel"])
    ctx.step(A, "thought", "محاضرة اتلغت: هلاقيها في التقويم، ألغي الميعاد ده بس، وأعيد توزيع الوقت اللي اتحرر", "A class was cancelled: find it, cancel only that occurrence, and re-plan the time it frees")
    found = call(ctx, A, "calendar.find_event", date=fmt_date(d), time=e.get("time"), kind=e.get("kind"), course=(e.get("courses") or [None])[0], title=label or None)
    if len(found) != 1 and e.get("choice"):
        found = [o for o in call(ctx, A, "calendar.find_event", date=fmt_date(d)) if o["key"] == e["choice"]] or found
    if not found:
        allday = call(ctx, A, "calendar.find_event", date=fmt_date(d))
        if not allday:
            return Result(l(f"مفيش مواعيد في تقويمك يوم {l.date(d)}. قولي اليوم أو الساعة الصح.", f"No events on {l.date(d)} in your calendar. Tell me the right day or time."), agent=A)
        text, aw = ask(ctx, A, "lecture_cancelled", e, "choice", "مش متأكد أنهي واحدة تقصد. اكتب رقمها:\n" + "\n".join(f"{n}. {o['title']} — {l.time(parse_dt(o['start_at']))}" for n, o in enumerate(allday, 1)),
                       "I am not sure which one you mean. Reply with its number:\n" + "\n".join(f"{n}. {o['title']} — {l.time(parse_dt(o['start_at']))}" for n, o in enumerate(allday, 1)),
                       candidates=[{"key": o["key"]} for o in allday])
        return Result(text, awaiting=aw, agent=A)
    if len(found) > 1:
        text, aw = ask(ctx, A, "lecture_cancelled", e, "choice", "لقيت أكتر من موعد. اكتب رقم اللي اتلغى:\n" + "\n".join(f"{n}. {o['title']} — {l.time(parse_dt(o['start_at']))}" for n, o in enumerate(found, 1)),
                       "I found several. Reply with the number of the cancelled one:\n" + "\n".join(f"{n}. {o['title']} — {l.time(parse_dt(o['start_at']))}" for n, o in enumerate(found, 1)),
                       candidates=[{"key": o["key"]} for o in found])
        return Result(text, awaiting=aw, agent=A)
    occ = found[0]
    freed = int((parse_dt(occ["end_at"]) - parse_dt(occ["start_at"])).total_seconds() // 60)
    before = call(ctx, A, "plan.compute", start=fmt_date(_today(ctx)), days=7)
    after = call(ctx, A, "plan.compute", start=fmt_date(_today(ctx)), days=7, cancel=[(occ["event_id"], occ["date"])])
    old = {(b["title"], b["start_at"]) for b in before.blocks}
    new = [b for b in after.blocks if (b["title"], b["start_at"]) not in old]
    notes = _habit_review(ctx, after)
    lines = [l(f"فهمت: «{occ['title']}» يوم {l.date(parse_dt(occ['start_at']).date())} الساعة {l.time(parse_dt(occ['start_at']))} اتلغت، وده بيحرر {l.duration(freed)}.",
               f"Understood: “{occ['title']}” on {l.date(parse_dt(occ['start_at']).date())} at {l.time(parse_dt(occ['start_at']))} is cancelled, freeing {l.duration(freed)}.")]
    if occ["recurring"]:
        lines.append(l("هلغي الميعاد ده بس، والمحاضرات الأسبوعية الجاية زي ما هي.", "I will cancel only this occurrence; future weekly sessions stay."))
    if new:
        lines += [l("وده التعديل المقترح في جدولك:", "Suggested changes to your schedule:"), blocks_text(l, new, 8)]
    else:
        lines.append(l("مش محتاج تعديل في باقي الجدول.", "No other schedule changes are needed."))
    lines += notes
    draft = _day_plan_draft(ctx, after, _today(ctx), 7, l("إلغاء المحاضرة وإعادة التخطيط", "Cancel the class and re-plan"),
                            l(f"إلغاء ميعاد واحد + {len(new)} فترة جديدة", f"Cancel one occurrence + {len(new)} new blocks"),
                            extra=[{"type": "event.cancel_occurrence", "args": {"event_id": occ["event_id"], "date": occ["date"]}}])
    draft.destructive = True
    return Result("\n".join(lines), [draft], {"event_id": occ["event_id"]}, agent=A)


def _add_task(ctx: Ctx, e: dict, raw: str, urgent: bool) -> Result:
    l = ctx.l
    title = e.get("title") or clean_title(raw, W["task"], W["urgent"], W["add"], ("مستعجل", "اضافه"))
    if not title:
        text, aw = ask(ctx, A, "urgent_task" if urgent else "add_task", e, "title", "اسم المهمة إيه؟", "What is the task called?")
        return Result(text, awaiting=aw, agent=A)
    est = int(e.get("duration") or 60)
    due = None
    assumed = False
    if e.get("date"):
        t = e.get("time", "23:00")
        due = at(parse_date_str(e["date"]), int(t[:2]) * 60 + int(t[3:]))
    elif urgent:
        due, assumed = at(_today(ctx) + timedelta(days=1), 23 * 60), True
    prio = 1 if urgent or any(w in normalize(raw) for w in ("مهم", "important", "high priority")) else 2
    args = {"title": title, "priority": prio, "est_minutes": est, "due_at": fmt_dt(due) if due else None, "course_code": (e.get("courses") or [None])[0]}
    summary = l(f"{title} — {l.duration(est)}" + (f" — {due_text(l, due, ctx.now)}" if due else ""), f"{title} — {l.duration(est)}" + (f" — {due_text(l, due, ctx.now)}" if due else ""))
    lines = [l(f"هضيف المهمة «{title}» ({l.duration(est)})" + (f"، {due_text(l, due, ctx.now)}" if due else "") + ".",
               f"I will add the task “{title}” ({l.duration(est)})" + (f", {due_text(l, due, ctx.now)}" if due else "") + ".")]
    if assumed:
        lines.append(l("مقلتش ميعاد فافترضت بكرة آخر اليوم. تقدر تعدّله قبل ما توافق.", "You gave no deadline, so I assumed the end of tomorrow. You can edit it before accepting."))
    if not urgent:
        return Result("\n".join(lines), [Draft(l("إضافة مهمة", "Add a task"), summary, [{"type": "task.create", "args": args}])], agent=A)
    item = {"key": "tNEW", "ref_type": "task", "ref_id": -1, "title": title, "due_at": args["due_at"], "due": due, "est": est, "priority": 1, "status": "todo",
            "raw_status": "todo", "course_code": args["course_code"], "project_id": None, "project_name": None, "actual_minutes": None, "started_at": None, "completed_at": None}
    ctx.step(A, "thought", "مهمة مستعجلة: هضيفها وأعيد ترتيب الأسبوع حواليها بس مش هلغي حاجة من غير موافقتك", "Urgent task: I will add it and re-plan the week around it, cancelling nothing without your approval")
    days = max(2, min(14, (due.date() - _today(ctx)).days + 1)) if due else 7
    before = call(ctx, A, "plan.compute", start=fmt_date(_today(ctx)), days=days)
    after = call(ctx, A, "plan.compute", start=fmt_date(_today(ctx)), days=days, extra_items=[item])
    mine = [b for b in after.blocks if b["ref_type"] == "task" and b["ref_id"] == -1]
    moved = {(b["title"], b["start_at"]) for b in before.blocks} - {(b["title"], b["start_at"]) for b in after.blocks}
    notes = _habit_review(ctx, after)
    if mine:
        lines += [l("هحطها في:", "I will place it at:"), blocks_text(l, mine, 6)]
    if moved:
        lines.append(l(f"ده هيزحزح {len(moved)} فترة من خطتك الحالية.", f"This shifts {len(moved)} blocks of your current plan."))
    still = [u for u in after.unscheduled if u["ref_type"] == "task" and u["ref_id"] == -1]
    if still:
        lines.append(l("تحذير: مفيش وقت كفاية قبل الميعاد.", "Warning: there is not enough time before the deadline."))
    lines += plan_note(l, after.adjustments) + notes
    create = {"type": "task.create", "args": args}
    replan = _day_plan_draft(ctx, after, _today(ctx), days, "", "", {"-1": 0}, [create]).actions
    draft = Draft(l("إضافة المهمة المستعجلة وإعادة التخطيط", "Add the urgent task and re-plan"), summary, replan,
                  options=[{"id": "replan", "title": l("أضيف وأعيد ترتيب الأسبوع", "Add and re-plan the week"), "summary": l(f"{len(mine)} فترة للمهمة + تعديل الخطة", f"{len(mine)} blocks for it + plan update"), "actions": replan},
                           {"id": "only_add", "title": l("أضيف المهمة بس", "Only add the task"), "summary": l("من غير ما أغير الجدول", "Without changing the schedule"), "actions": [create]}],
                  preview={"blocks": after.blocks, "adjustments": after.adjustments})
    return Result("\n".join(lines), [draft], agent=A)


def _add_event(ctx: Ctx, e: dict, raw: str) -> Result:
    l = ctx.l
    kind = e.get("kind") or "other"
    if "date" not in e or "time" not in e:
        text, aw = ask(ctx, A, "add_event", e, "datetime", "اليوم والساعة إيه؟ (مثلًا: يوم الأحد الساعة 10 صباحًا)", "What day and time? (e.g. Sunday at 10am)")
        return Result(text, awaiting=aw, agent=A)
    course = (e.get("courses") or [None])[0]
    label = clean_title(raw, KIND_DROP, W["add"]) or ""
    if label.lower() == (course or "").lower():
        label = course or ""
    title = f"{l.kind(kind)} {label}".strip() if label else (f"{l.kind(kind)} {course}" if course else l.kind(kind))
    day = parse_date_str(e["date"])
    h, m = map(int, e["time"].split(":"))
    start = at(day, h * 60 + m)
    if e.get("end_time"):
        end = at(day, int(e["end_time"][:2]) * 60 + int(e["end_time"][3:]))
    else:
        end = start + timedelta(minutes=int(e.get("duration") or DEFAULT_MINUTES[kind]))
    weekly = any(w in normalize(raw) for w in ("كل اسبوع", "اسبوعي", "weekly", "every week"))
    args = {"kind": kind, "title": title, "course_code": course, "start_at": fmt_dt(start), "end_at": fmt_dt(end), "repeat": "weekly" if weekly else "none", "repeat_until": None}
    clash = [o for o in call(ctx, A, "calendar.occurrences", start=fmt_dt(start), end=fmt_dt(end))]
    lines = [l(f"هضيف «{title}» يوم {l.date(day)} من {l.time(start)} لـ {l.time(end)}" + (" وبيتكرر كل أسبوع" if weekly else "") + ".",
               f"I will add “{title}” on {l.date(day)} from {l.time(start)} to {l.time(end)}" + (", repeating weekly" if weekly else "") + ".")]
    if clash:
        lines.append(l(f"تنبيه: بيتعارض مع «{clash[0]['title']}» في نفس الوقت. تقدر تعدّل الوقت قبل الموافقة.", f"Note: it overlaps with “{clash[0]['title']}”. You can edit the time before accepting."))
    return Result("\n".join(lines), [Draft(l("إضافة موعد", "Add an event"), f"{title} — {l.date(day)} {l.time(start)}", [{"type": "event.create", "args": args}])], agent=A)


def _conflicts(ctx: Ctx, e: dict, raw: str) -> Result:
    l = ctx.l
    res = call(ctx, A, "calendar.conflicts", days=14)
    found = res["conflicts"]
    if not found:
        return Result(l("مفيش أي تعارض في مواعيدك خلال الأسبوعين الجايين.", "No conflicts in your events for the next two weeks."), agent=A)
    by_key = {o["key"]: o for o in res["occurrences"]}
    lines = [l(f"لقيت {len(found)} تعارض:", f"Found {len(found)} conflicts:")]
    for c in found[:8]:
        a, b = by_key.get(c["a"]), by_key.get(c["b"])
        if a and b:
            lines.append(f"• {l.date(parse_dt(a['start_at']).date())}: {a['title']} ⟷ {b['title']}")
    lines.append(l("حدد واحد منهم وقولي أنقله أو ألغيه.", "Tell me which one to move or cancel."))
    return Result("\n".join(lines), data={"conflicts": found}, agent=A)


def _risk(ctx: Ctx, e: dict, raw: str) -> Result:
    l = ctx.l
    r = call(ctx, A, "risk.assess")
    level = {"low": l("منخفض", "low"), "medium": l("متوسط", "medium"), "high": l("عالي", "high")}[r["level"]]
    lines = [l(f"مستوى الضغط عندك {level} ({r['score']}/100).", f"Your pressure level is {level} ({r['score']}/100).")]
    if r["factors"]:
        lines.append(l("الأسباب:", "Reasons:"))
        lines += [f"• {risk_text(l, f)}" for f in r["factors"]]
        lines.append(l("اللي أنصح بيه:", "What I suggest:"))
        lines += [f"• {risk_text(l, s)}" for s in r["suggestions"]]
    else:
        lines.append(l("مفيش مؤشرات خطر دلوقتي.", "No risk signals right now."))
    drafts = []
    if r["level"] != "low":
        plan = call(ctx, A, "plan.compute", start=fmt_date(_today(ctx)), days=7)
        if plan.blocks:
            drafts.append(_day_plan_draft(ctx, plan, _today(ctx), 7, l("تثبيت خطة الأسبوع لتخفيف الضغط", "Save a 7-day plan to ease the pressure"), l(f"{len(plan.blocks)} فترة موزعة على الأسبوع", f"{len(plan.blocks)} blocks over the week")))
    return Result("\n".join(lines), drafts, {"risk": r}, agent=A)


def _weekly(ctx: Ctx, e: dict, raw: str) -> Result:
    l = ctx.l
    week_ago = ctx.now - timedelta(days=7)
    items = call(ctx, A, "tasks.list_open")
    snap = ctx.snap()
    done = [i for i in snap.items if i["status"] == "done" and i["completed_at"] and parse_dt(i["completed_at"]) >= week_ago]
    focus = sum(int((parse_dt(b["end_at"]) - parse_dt(b["start_at"])).total_seconds() // 60) for b in snap.blocks if b["done"] and parse_dt(b["start_at"]) >= week_ago and b["kind"] in ("task", "review"))
    pace = call(ctx, A, "pace.reflection")
    risk = call(ctx, A, "risk.assess")
    ctx.send(A, "habit", "weekly_habits", {}, "محتاج التزام العادات خلال الأسبوع", "I need this week's habit adherence")
    try:
        habits = habit_agent.weekly(ctx)
    except PermissionOff:
        habits = []
    lines = [l("ملخص أسبوعك:", "Your week in review:"),
             l(f"• خلّصت {len(done)} مهمة، وركزت {l.duration(focus)} (من الفترات اللي علّمت عليها).", f"• Finished {len(done)} tasks and focused {l.duration(focus)} (from blocks you ticked)."),
             l(f"• لسه عندك {len(items)} مهمة مفتوحة.", f"• {len(items)} tasks are still open.")]
    lines += habits
    g = pace["global"]
    if g["samples"]:
        lines.append(l(f"• بتاخد في المتوسط {g['factor']}× من تقديرك للمهام (من {g['samples']} مهمة)، وبعدّل خطتك بناءً عليه.", f"• You take about {g['factor']}× your estimates (from {g['samples']} tasks); plans adapt to that."))
    for c, p in pace["courses"].items():
        lines.append(l(f"   – مادة {c}: {p['factor']}×", f"   – course {c}: {p['factor']}×"))
    lines.append(l(f"• ضغط الأسبوعين الجايين: {dict(low='منخفض', medium='متوسط', high='عالي')[risk['level']]} ({risk['score']}/100).", f"• Pressure over the next two weeks: {risk['level']} ({risk['score']}/100)."))
    return Result("\n".join(lines), data={"done": len(done), "focus": focus}, agent=A)


def _delete(ctx: Ctx, e: dict, raw: str) -> Result:
    l = ctx.l
    n = normalize(raw)
    want = {"task": any(w in n for w in W["task"]), "event": any(w in n for w in W["classword"] + W["quiz"] + W["exam"]) or "موعد" in n or "event" in n,
            "habit": any(w in n for w in W["habit"])}
    query = e.get("title") or clean_title(raw, W["delete"], W["task"], W["classword"], W["habit"], ("موعد", "event"))
    if e.get("choice") is not None and e.get("candidates"):
        cands = [c for c in e["candidates"] if c["ref"] == e["choice"]]
    else:
        if not query:
            text, aw = ask(ctx, A, "delete", e, "title", "عاوز تمسح إيه بالظبط؟ اكتب اسمه.", "What exactly do you want to delete? Type its name.")
            return Result(text, awaiting=aw, agent=A)
        cands = []
        if want["task"] or not any(want.values()):
            for t in call(ctx, A, "tasks.find", title=query):
                cands.append({"type": "task", "id": t["id"], "title": t["title"], "ref": f"task:{t['id']}"})
        if want["habit"] or not any(want.values()):
            try:
                for h in call(ctx, A, "habits.find", title=query):
                    cands.append({"type": "habit", "id": h["id"], "title": h["name"], "ref": f"habit:{h['id']}"})
            except PermissionOff:
                pass
        if want["event"] or not any(want.values()):
            occs = call(ctx, A, "calendar.occurrences", start=fmt_dt(at(_today(ctx), 0)), end=fmt_dt(at(_today(ctx), 0) + timedelta(days=60)))
            seen = set()
            for o in occs:
                if o["event_id"] not in seen and similarity(query, o["title"]) >= 0.5:
                    seen.add(o["event_id"])
                    cands.append({"type": "event", "id": o["event_id"], "title": o["title"], "ref": f"event:{o['event_id']}", "date": o["date"], "recurring": o["recurring"]})
    if not cands:
        return Result(l(f"ملقتش حاجة باسم «{query}». جرّب اسم تاني.", f"I could not find anything called “{query}”. Try another name."), agent=A)
    if len(cands) > 1:
        names = [f"{i}. {c['title']} ({l(*{'task': ('مهمة', 'task'), 'event': ('موعد', 'event'), 'habit': ('عادة', 'habit')}[c['type']])})" for i, c in enumerate(cands, 1)]
        text, aw = ask(ctx, A, "delete", {**e, "title": query, "candidates": cands}, "choice", "لقيت أكتر من واحد. اكتب رقم اللي تمسحه:\n" + "\n".join(names), "I found several. Reply with the number to delete:\n" + "\n".join(names))
        return Result(text, awaiting=aw, agent=A)
    c = cands[0]
    if c["type"] == "task":
        d = Draft(l("حذف مهمة", "Delete a task"), c["title"], [{"type": "task.delete", "args": {"id": c["id"]}}], destructive=True)
    elif c["type"] == "habit":
        d = Draft(l("حذف عادة", "Delete a habit"), c["title"], [{"type": "habit.delete", "args": {"id": c["id"]}}], destructive=True)
    else:
        whole = {"type": "event.delete", "args": {"id": c["id"]}}
        d = Draft(l("حذف موعد", "Delete an event"), c["title"], [whole], destructive=True)
        if c.get("recurring"):
            one = {"type": "event.cancel_occurrence", "args": {"event_id": c["id"], "date": c["date"]}}
            d.options = [{"id": "one", "title": l("المرة الجاية بس", "Only the next occurrence"), "summary": c["date"], "actions": [one]},
                         {"id": "all", "title": l("كل المرات (المحاضرة كلها)", "The whole series"), "summary": l("مش هتقدر ترجعها", "Cannot be undone"), "actions": [whole]}]
    return Result(l(f"هتمسح «{c['title']}». ده مش هيتنفذ إلا لما توافق.", f"This will delete “{c['title']}”, but only after you approve."), [d], agent=A)
