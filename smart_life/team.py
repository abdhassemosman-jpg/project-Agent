"""Team project logic (pure): split a project into phases, allocate tasks by skills + availability,
rebalance overloaded members and detect delays. The DB glue is in ``team_db.py``."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Iterable, Optional

from .timeutil import at, fmt_dt

# ---------------------------------------------------------------------------------- skills
SKILL_SYNONYMS: dict[str, tuple[str, ...]] = {
    "frontend": ("frontend", "front-end", "front", "واجهة", "واجهات", "react", "html", "css", "js", "javascript", "ui", "vue"),
    "backend": ("backend", "back-end", "back", "سيرفر", "خادم", "python", "django", "fastapi", "flask", "api", "node", "java"),
    "database": ("database", "db", "sql", "داتابيز", "قاعدة", "قواعد", "mysql", "postgres", "postgresql", "sqlite"),
    "design": ("design", "figma", "تصميم", "ux", "photoshop"),
    "testing": ("testing", "test", "qa", "اختبار", "تست"),
    "writing": ("writing", "report", "تقرير", "توثيق", "documentation", "docs", "كتابة"),
    "presentation": ("presentation", "slides", "عرض", "powerpoint", "بريزنتيشن"),
    "analysis": ("analysis", "تحليل", "requirements", "متطلبات"),
    "ml": ("ml", "ai", "machine", "تعلم", "datascience", "deep", "nlp", "ذكاء"),
    "data": ("data", "بيانات", "pandas", "scraping"),
    "mobile": ("mobile", "android", "ios", "flutter", "موبايل", "تطبيق"),
}
_CANON = {syn: skill for skill, syns in SKILL_SYNONYMS.items() for syn in syns}


def normalize_skills(text: Iterable[str] | str) -> set[str]:
    if isinstance(text, str):
        tokens = re.split(r"[,،;/\s]+", text.lower())
    else:
        tokens = [t.lower() for t in text]
    return {_CANON.get(t, t) for t in tokens if t}


# ---------------------------------------------------------------------------------- split
@dataclass(frozen=True)
class Step:
    key: str
    ar: str
    en: str
    phase_ar: str
    phase_en: str
    weight: int
    skills: tuple[str, ...]
    deps: tuple[str, ...] = ()


_COMMON_TAIL = (
    Step("doc", "التوثيق وكتابة التقرير", "Documentation and report", "التوثيق", "Documentation", 2, ("writing",), ("req",)),
    Step("pres", "إعداد العرض التقديمي والتسليم", "Presentation and final delivery", "التسليم", "Delivery", 1, ("presentation", "writing"), ("doc",)),
)

TEMPLATES: dict[str, tuple[Step, ...]] = {
    "web": (
        Step("req", "تحليل المتطلبات", "Requirements analysis", "التحليل", "Analysis", 1, ("analysis", "writing")),
        Step("db", "تصميم قاعدة البيانات", "Database design", "التصميم", "Design", 1, ("database",), ("req",)),
        Step("ui", "تصميم الواجهات", "UI/UX design", "التصميم", "Design", 1, ("design", "frontend"), ("req",)),
        Step("fe", "تطوير الواجهة الأمامية", "Frontend development", "التنفيذ", "Development", 3, ("frontend",), ("ui",)),
        Step("be", "تطوير الخادم الخلفي", "Backend development", "التنفيذ", "Development", 3, ("backend", "database"), ("db",)),
        Step("test", "الربط والاختبار", "Integration and testing", "الاختبار", "Testing", 2, ("testing", "backend", "frontend"), ("fe", "be")),
        *_COMMON_TAIL[:1],
        Step("pres", "إعداد العرض التقديمي والتسليم", "Presentation and final delivery", "التسليم", "Delivery", 1, ("presentation", "writing"), ("test", "doc")),
    ),
    "mobile": (
        Step("req", "تحليل المتطلبات", "Requirements analysis", "التحليل", "Analysis", 1, ("analysis", "writing")),
        Step("ui", "تصميم شاشات التطبيق", "App screen design", "التصميم", "Design", 1, ("design", "mobile"), ("req",)),
        Step("db", "تصميم البيانات والـ API", "Data and API design", "التصميم", "Design", 1, ("database", "backend"), ("req",)),
        Step("app", "تطوير التطبيق", "App development", "التنفيذ", "Development", 3, ("mobile",), ("ui",)),
        Step("be", "تطوير الخادم", "Backend development", "التنفيذ", "Development", 3, ("backend", "database"), ("db",)),
        Step("test", "الربط والاختبار", "Integration and testing", "الاختبار", "Testing", 2, ("testing", "mobile"), ("app", "be")),
        *_COMMON_TAIL[:1],
        Step("pres", "إعداد العرض التقديمي والتسليم", "Presentation and final delivery", "التسليم", "Delivery", 1, ("presentation", "writing"), ("test", "doc")),
    ),
    "ai": (
        Step("req", "تحديد المشكلة والمتطلبات", "Problem definition and requirements", "التحليل", "Analysis", 1, ("analysis", "writing")),
        Step("data", "جمع البيانات وتنظيفها", "Data collection and cleaning", "البيانات", "Data", 2, ("data",), ("req",)),
        Step("model", "بناء وتدريب النموذج", "Model building and training", "النمذجة", "Modelling", 3, ("ml",), ("data",)),
        Step("eval", "تقييم النموذج وتحسينه", "Model evaluation and tuning", "النمذجة", "Modelling", 2, ("ml", "testing"), ("model",)),
        Step("app", "دمج النموذج في واجهة أو خدمة", "Integrate the model into an interface or service", "التنفيذ", "Development", 2, ("backend", "frontend"), ("model",)),
        *_COMMON_TAIL[:1],
        Step("pres", "إعداد العرض التقديمي والتسليم", "Presentation and final delivery", "التسليم", "Delivery", 1, ("presentation", "writing"), ("eval", "app", "doc")),
    ),
    "generic": (
        Step("req", "فهم المطلوب والتخطيط", "Understand the brief and plan", "التخطيط", "Planning", 1, ("analysis", "writing")),
        Step("res", "البحث وجمع المراجع", "Research and references", "البحث", "Research", 2, ("writing", "analysis"), ("req",)),
        Step("impl", "التنفيذ الأساسي", "Core implementation", "التنفيذ", "Development", 3, ("backend", "frontend", "data"), ("req",)),
        Step("test", "المراجعة والاختبار", "Review and testing", "الاختبار", "Testing", 2, ("testing",), ("impl",)),
        *_COMMON_TAIL[:1],
        Step("pres", "إعداد العرض التقديمي والتسليم", "Presentation and final delivery", "التسليم", "Delivery", 1, ("presentation", "writing"), ("test", "doc")),
    ),
}

_TYPE_WORDS = {
    "web": ("web", "website", "موقع", "ويب", "html", "react", "django", "fastapi", "flask", "منصة"),
    "mobile": ("mobile", "android", "ios", "flutter", "موبايل", "تطبيق", "app"),
    "ai": ("ai", "ذكاء", "machine", "learning", "model", "نموذج", "تعلم", "deep", "nlp", "vision", "تصنيف"),
}


def detect_project_type(*texts: Optional[str]) -> str:
    words = set(re.split(r"[^\w؀-ۿ]+", " ".join(t or "" for t in texts).lower()))
    scores = {t: sum(1 for w in ws if w in words) for t, ws in _TYPE_WORDS.items()}
    best = max(scores.items(), key=lambda kv: (kv[1], -list(_TYPE_WORDS).index(kv[0])))
    return best[0] if best[1] > 0 else "generic"


def split_project(name: str, description: str, requirements: str, deadline: datetime, now: datetime, lang: str = "ar") -> dict:
    """Propose phases and tasks with dependencies and backwards-planned due dates."""
    kind = detect_project_type(name, description, requirements)
    steps = TEMPLATES[kind]
    index = {s.key: i for i, s in enumerate(steps)}
    depth: dict[str, int] = {}

    def d(step: Step) -> int:
        if step.key not in depth:
            depth[step.key] = 0 if not step.deps else 1 + max(d(steps[index[k]]) for k in step.deps)
        return depth[step.key]

    for s in steps:
        d(s)
    layers = max(depth.values()) + 1
    layer_w = [max(s.weight for s in steps if depth[s.key] == i) for i in range(layers)]
    total_w = sum(layer_w)

    start = at(now.date() + timedelta(days=1), 0)
    total_days = max(1.0, (deadline - start).total_seconds() / 86400)
    buffer_days = max(1.0, total_days * 0.1) if total_days > 4 else 0.0
    usable = max(0.5, total_days - buffer_days)
    tight = total_days < 7

    ends: list[datetime] = []
    cum = 0
    for w in layer_w:
        cum += w
        end_day = start + timedelta(days=usable * cum / total_w)
        end = min(deadline, at(end_day.date(), 23 * 60))
        ends.append(max(end, now + timedelta(hours=12)))

    tasks = []
    for s in steps:
        tasks.append({
            "idx": index[s.key], "key": s.key,
            "title": s.ar if lang == "ar" else s.en,
            "phase": s.phase_ar if lang == "ar" else s.phase_en,
            "est_minutes": s.weight * 180,
            "skills": list(s.skills),
            "depends_on": [index[k] for k in s.deps],
            "due_at": fmt_dt(min(ends[depth[s.key]], deadline)),
            "priority": 1 if s.weight >= 3 or depth[s.key] == layers - 1 else 2,
        })
    return {"type": kind, "tasks": tasks, "tight_deadline": tight, "layers": layers}


# ---------------------------------------------------------------------------------- allocation
@dataclass
class MemberInfo:
    user_id: int
    name: str
    skills: set[str]
    capacity_minutes: int  # time this member can realistically give the project before the deadline
    exam_dates: set[date] = field(default_factory=set)  # dates of quizzes/exams (never shown to teammates)
    current_minutes: int = 0  # project work already assigned and unfinished
    availability_shared: bool = True


def _exam_clash(task_due: Optional[datetime], exams: set[date]) -> bool:
    if task_due is None:
        return False
    return any(0 <= (e - task_due.date()).days <= 2 for e in exams)


def score_candidate(task: dict, m: MemberInfo, assigned: dict[int, int]) -> tuple[float, dict]:
    t_skills = normalize_skills(task.get("skills") or [])
    match_set = t_skills & m.skills
    match = len(match_set) / max(1, len(t_skills))
    load_after = (assigned[m.user_id] + task["est_minutes"]) / max(1, m.capacity_minutes)
    clash = _exam_clash(task.get("due"), m.exam_dates)
    score = 50 * match + 40 * (1 - min(1.5, load_after)) - (25 if clash else 0)
    return score, {"match": sorted(match_set), "load_pct": round(100 * load_after), "exam_clash": clash}


def allocate(tasks: list[dict], members: list[MemberInfo], exclude: Optional[set[tuple[int, int]]] = None) -> dict:
    """Greedy, load-aware allocation. ``tasks`` need id, est_minutes, skills, due (datetime|None).

    ``exclude`` holds (task_id, user_id) pairs that a member already refused during negotiation.
    """
    exclude = exclude or set()
    assigned = {m.user_id: m.current_minutes for m in members}
    count = {m.user_id: 0 for m in members}
    result: dict[int, int] = {}
    rationale: list[dict] = []
    for task in sorted(tasks, key=lambda t: (-t["est_minutes"], t["due"] or datetime.max, t["id"])):
        options = []
        for m in members:
            if (task["id"], m.user_id) in exclude:
                continue
            score, why = score_candidate(task, m, assigned)
            options.append((score - 5 * count[m.user_id], -m.user_id, m, why))
        if not options:
            continue
        options.sort(key=lambda o: (o[0], o[1]), reverse=True)
        _, _, best, why = options[0]
        result[task["id"]] = best.user_id
        assigned[best.user_id] += task["est_minutes"]
        count[best.user_id] += 1
        rationale.append({"task_id": task["id"], "user_id": best.user_id, **why,
                          "alternatives": [o[2].user_id for o in options[1:3]]})
    summary = {
        m.user_id: {"assigned_minutes": assigned[m.user_id], "capacity_minutes": m.capacity_minutes,
                    "load_pct": round(100 * assigned[m.user_id] / max(1, m.capacity_minutes))}
        for m in members
    }
    warnings = [{"code": "MEMBER_OVERLOADED", "user_id": uid, "load_pct": s["load_pct"]} for uid, s in summary.items() if s["load_pct"] > 90]
    return {"assignments": result, "rationale": rationale, "summary": summary, "warnings": warnings}


def rebalance(tasks: list[dict], members: list[MemberInfo], threshold: float = 0.9) -> dict:
    """Move the smallest unfinished tasks away from members above ``threshold`` of their capacity."""
    by_id = {m.user_id: m for m in members}
    loads = {m.user_id: 0 for m in members}
    open_tasks = [t for t in tasks if t["status"] in ("not_started", "in_progress") and t.get("assignee_id") in by_id]
    for t in open_tasks:
        loads[t["assignee_id"]] += t["est_minutes"]
    changes = []
    for uid in sorted(loads, key=lambda u: -loads[u] / max(1, by_id[u].capacity_minutes)):
        cap = by_id[uid].capacity_minutes
        movable = sorted((t for t in open_tasks if t["assignee_id"] == uid and t["status"] == "not_started"), key=lambda t: t["est_minutes"])
        for t in movable:
            if loads[uid] <= threshold * cap:
                break
            targets = []
            for m in members:
                if m.user_id == uid:
                    continue
                score, why = score_candidate(t, m, loads)
                if (loads[m.user_id] + t["est_minutes"]) / max(1, m.capacity_minutes) <= threshold:
                    targets.append((score, -m.user_id, m, why))
            if not targets:
                continue
            targets.sort(key=lambda o: (o[0], o[1]), reverse=True)
            _, _, best, why = targets[0]
            changes.append({"task_id": t["id"], "from": uid, "to": best.user_id, "match": why["match"], "load_pct": why["load_pct"]})
            loads[uid] -= t["est_minutes"]
            loads[best.user_id] += t["est_minutes"]
            t["assignee_id"] = best.user_id
    return {"changes": changes, "loads": {uid: round(100 * l / max(1, by_id[uid].capacity_minutes)) for uid, l in loads.items()}}


# ---------------------------------------------------------------------------------- progress & delays
STATUS_PROGRESS = {"not_started": 0.0, "in_progress": 0.4, "needs_review": 0.9, "done": 1.0}


def progress_pct(tasks: list[dict]) -> int:
    total = sum(t["est_minutes"] for t in tasks)
    if total == 0:
        return 0
    return round(100 * sum(t["est_minutes"] * STATUS_PROGRESS[t["status"]] for t in tasks) / total)


def detect_delays(tasks: list[dict], now: datetime, deadline: datetime, created: datetime, loads_pct: Optional[dict[int, int]] = None) -> dict:
    """Late tasks, tasks likely to slip, and everything blocked by them."""
    loads_pct = loads_pct or {}
    open_ = {t["id"]: t for t in tasks if t["status"] != "done"}
    issues: dict[int, dict] = {}

    def flag(tid: int, code: str, **extra) -> None:
        issues.setdefault(tid, {"task_id": tid, "codes": [], "via": []})
        if code not in issues[tid]["codes"]:
            issues[tid]["codes"].append(code)
        for k, v in extra.items():
            issues[tid][k] = v

    for t in open_.values():
        due = t["due"]
        if due and due < now:
            flag(t["id"], "OVERDUE", days_late=max(1, (now - due).days))
        elif due and t["status"] == "not_started" and due - now <= timedelta(hours=48):
            flag(t["id"], "NOT_STARTED_SOON")
        if t.get("assignee_id") is None and due and due - now <= timedelta(days=7):
            flag(t["id"], "UNASSIGNED")
        if t.get("assignee_id") is not None and loads_pct.get(t["assignee_id"], 0) > 100:
            flag(t["id"], "ASSIGNEE_OVERLOADED")

    changed = True
    while changed:  # propagate: a task that depends on a late task is affected
        changed = False
        for t in open_.values():
            for dep in t["depends_on"]:
                if dep in issues and any(c in issues[dep]["codes"] for c in ("OVERDUE", "NOT_STARTED_SOON", "BLOCKED_BY_DELAY")):
                    before = len(issues.get(t["id"], {}).get("codes", []))
                    flag(t["id"], "BLOCKED_BY_DELAY")
                    if dep not in issues[t["id"]]["via"]:
                        issues[t["id"]]["via"].append(dep)
                    if len(issues[t["id"]]["codes"]) != before:
                        changed = True

    pct = progress_pct(tasks)
    span = max(1.0, (deadline - created).total_seconds())
    expected = max(0, min(100, round(100 * (now - created).total_seconds() / span)))
    behind = pct + 20 < expected
    at_risk = bool(any("OVERDUE" in i["codes"] for i in issues.values())) or behind
    return {"issues": list(issues.values()), "progress_pct": pct, "expected_pct": expected,
            "deadline_at_risk": at_risk, "days_left": max(0, (deadline - now).days)}


# ---------------------------------------------------------------------------------- negotiation
def required_voters(changes: list[dict], proposer: Optional[int], owner: int) -> set[int]:
    voters = {owner}
    for c in changes:
        voters.add(c["to"])
        if c.get("from") is not None:
            voters.add(c["from"])
    if proposer is not None:
        voters.discard(proposer)
    return voters


def resolve_votes(required: set[int], votes: dict[int, bool]) -> str:
    """'approved' once everyone required said yes, 'rejected' on the first no, else 'pending'."""
    if any(v is False for u, v in votes.items() if u in required):
        return "rejected"
    return "approved" if required <= {u for u, v in votes.items() if v} else "pending"
