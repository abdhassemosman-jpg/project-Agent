"""Early-warning model (predictive risk). Transparent rules, not a black box: every point of the
score comes from a named factor the student can read and act on."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional

from .calendar_svc import HIGH_STAKES, occurrences
from .planner import REVIEW_NEED, PlanResult, plan_range
from .snapshot import Snapshot
from .timeutil import at, fmt_date, parse_dt

HORIZON_DAYS = 14


def assess_risk(snap: Snapshot, plan: Optional[PlanResult] = None, on_probation: bool = False) -> dict:
    now = snap.now
    today = now.date()
    plan = plan or plan_range(snap, today, HORIZON_DAYS)
    horizon_end = at(today, 0) + timedelta(days=HORIZON_DAYS)
    occs = occurrences(snap.events, snap.exceptions, now, horizon_end)

    factors: list[dict] = []

    # deadlines: work items, quizzes, exams
    deadlines: list[tuple[datetime, str]] = []
    for it in snap.items:
        if it["status"] != "done" and it["due"] is not None and now <= it["due"] <= horizon_end:
            deadlines.append((it["due"], it["title"]))
    for o in occs:
        if o["kind"] in HIGH_STAKES:
            deadlines.append((parse_dt(o["start_at"]), o["title"]))
    deadlines.sort()
    densest = None
    for i, (t0, _) in enumerate(deadlines):
        window = [d for d in deadlines[i:] if d[0] - t0 <= timedelta(hours=48)]
        if len(window) >= 3 and (densest is None or len(window) > len(densest)):
            densest = window
    if densest:
        factors.append({"code": "DEADLINE_CLUSTER", "points": 20, "count": len(densest),
                        "from": densest[0][0].strftime("%Y-%m-%dT%H:%M"), "titles": [t for _, t in densest][:4]})

    # a quiz/exam within 72 hours with too little revision done or planned
    done_minutes = snap.done_block_minutes()
    for o in occs:
        start = parse_dt(o["start_at"])
        if o["kind"] in HIGH_STAKES and start - now <= timedelta(hours=72):
            need = REVIEW_NEED[o["kind"]]
            done = done_minutes.get(("event", o["event_id"]), 0)
            if done < need * 0.5:
                factors.append({"code": "EXAM_SOON_LOW_PREP", "points": 20, "title": o["title"], "kind": o["kind"],
                                "hours_left": round((start - now).total_seconds() / 3600), "done_minutes": done, "need_minutes": need,
                                "event_id": o["event_id"]})
                break

    overdue = [i for i in snap.items if i["status"] != "done" and i["due"] is not None and i["due"] < now]
    if overdue:
        factors.append({"code": "OVERDUE", "points": min(24, 8 * len(overdue)), "count": len(overdue),
                        "titles": [i["title"] for i in overdue][:4]})

    if plan.unscheduled:
        missing = sum(u["missing_minutes"] for u in plan.unscheduled)
        factors.append({"code": "OVERLOAD", "points": 25, "missing_minutes": missing,
                        "titles": [u["title"] for u in plan.unscheduled][:4]})

    ratios = [plan.utilization.get(fmt_date(today + timedelta(days=i)), {}).get("ratio", 0.0) for i in range(HORIZON_DAYS)]
    streak = best = 0
    for r in ratios:
        streak = streak + 1 if r >= 0.85 else 0
        best = max(best, streak)
    week = ratios[:7]
    no_rest = len(week) == 7 and all(r >= 0.6 for r in week)
    if best >= 4 or no_rest:
        factors.append({"code": "BURNOUT_STREAK", "points": 20, "days": best if best >= 4 else 7, "no_rest_day": no_rest})

    sleep = [h for h in snap.habits if h["category"] == "sleep" and h["active"]]
    if sleep and any(r >= 0.7 for r in ratios[:3]):
        week_ago = (today - timedelta(days=6)).isoformat()
        logs = [l for l in snap.habit_logs if l["habit_id"] == sleep[0]["id"] and l["date"] >= week_ago]
        done = sum(1 for l in logs if l["done"])
        if len(logs) >= 3 and done / len(logs) < 0.5:
            factors.append({"code": "SLEEP_DEBT", "points": 10, "rate": round(done / len(logs), 2)})

    if on_probation:
        factors.append({"code": "ACADEMIC_PROBATION", "points": 15})

    score = min(100, sum(f["points"] for f in factors))
    level = "high" if score >= 55 else "medium" if score >= 25 else "low"
    suggestions = _suggestions(factors)
    return {"score": score, "level": level, "factors": factors, "suggestions": suggestions,
            "daily_load": [{"date": fmt_date(today + timedelta(days=i)), "ratio": r} for i, r in enumerate(ratios)]}


_SUGGEST = {
    "DEADLINE_CLUSTER": "START_EARLY",
    "EXAM_SOON_LOW_PREP": "SCHEDULE_REVIEW",
    "OVERDUE": "CLEAR_OVERDUE",
    "OVERLOAD": "TRIM_OR_ASK_EXTENSION",
    "BURNOUT_STREAK": "TAKE_REST_DAY",
    "SLEEP_DEBT": "PROTECT_SLEEP",
    "ACADEMIC_PROBATION": "SEE_ADVISOR",
}


def _suggestions(factors: list[dict]) -> list[dict]:
    out = []
    for f in factors:
        code = _SUGGEST.get(f["code"])
        if code:
            out.append({"code": code, "for": f["code"], **{k: v for k, v in f.items() if k not in ("code", "points")}})
    return out


def risk_text(l, item: dict) -> str:
    """Human sentence for a factor or suggestion (``l`` is a texts.L)."""
    c = item["code"]
    if c == "DEADLINE_CLUSTER":
        return l(f"{item['count']} مواعيد تسليم أو امتحانات خلال 48 ساعة بداية من {l.date(parse_dt(item['from']).date())}",
                 f"{item['count']} deadlines or exams within 48 hours starting {l.date(parse_dt(item['from']).date())}")
    if c == "EXAM_SOON_LOW_PREP":
        return l(f"{item['title']} بعد حوالي {item['hours_left']} ساعة والمراجعة المنجزة أقل من نصف المطلوب",
                 f"{item['title']} is in about {item['hours_left']}h and less than half of the revision is done")
    if c == "OVERDUE":
        return l(f"{item['count']} مهام متأخرة عن موعدها", f"{item['count']} tasks are past their deadline")
    if c == "OVERLOAD":
        return l(f"مفيش وقت كفاية لـ {l.duration(item['missing_minutes'])} من الشغل المطلوب قبل مواعيده",
                 f"Not enough free time for {l.duration(item['missing_minutes'])} of work due before its deadline")
    if c == "BURNOUT_STREAK":
        return l("ضغط عالي متواصل من غير يوم راحة، وده بيزود خطر الإرهاق", "Sustained heavy load with no rest day raises burnout risk")
    if c == "SLEEP_DEBT":
        return l("التزامك بالنوم أقل من النص الأسبوع ده مع ضغط عالي", "Sleep habit under 50% this week while load is high")
    if c == "ACADEMIC_PROBATION":
        return l("معدلك التراكمي أقل من 2.00 (إنذار أكاديمي)", "Your cumulative GPA is below 2.00 (academic probation)")
    if c == "START_EARLY":
        return l("ابدأ في أقرب مهمة من المهام المتزاحمة النهارده بدل ما تتجمع", "Start the earliest of the clustered items today instead of letting them pile up")
    if c == "SCHEDULE_REVIEW":
        return l(f"احجز جلسات مراجعة لـ {item.get('title', '')} دلوقتي", f"Book revision sessions for {item.get('title', '')} now")
    if c == "CLEAR_OVERDUE":
        return l("خلّص أو أجّل رسميًا المهام المتأخرة الأول", "Finish or formally reschedule the overdue tasks first")
    if c == "TRIM_OR_ASK_EXTENSION":
        return l("قلّل المهام الأقل أهمية أو اطلب مهلة، واقتراح الجدول مش هيقدر يغطي كل حاجة", "Drop low-priority work or ask for an extension; the schedule cannot cover everything")
    if c == "TAKE_REST_DAY":
        return l("اختار يوم خفيف الأسبوع ده وانقل مهامه لأيام تانية", "Pick a lighter day this week and move its tasks elsewhere")
    if c == "PROTECT_SLEEP":
        return l("ثبّت ميعاد النوم قبل ما تزود ساعات المذاكرة", "Protect your sleep time before adding study hours")
    if c == "SEE_ADVISOR":
        return l("كلم المرشد الأكاديمي قبل ما تسجل الفصل الجاي", "Talk to your academic advisor before registering next term")
    return c
