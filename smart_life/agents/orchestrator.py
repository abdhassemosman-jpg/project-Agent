"""Orchestrator: understands a message, routes it to the right specialist agent, stores the proposals and
the ReAct trace, and carries a pending question (slot-filling) from one message to the next."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime

from ..db import ex, jdump, jload, q, q1
from ..timeutil import fmt_dt
from . import advisor_team_agents as at_agents, habit_agent, llm, planner_agent
from .actions import DESTRUCTIVE
from .core import Ctx, Draft, Result
from .nlu import NLUResult, entities_of, extract_title, normalize, parse

ROUTES = {
    "today_priorities": "planner", "plan_day": "planner", "quiz_study_plan": "planner", "lecture_cancelled": "planner", "add_task": "planner",
    "urgent_task": "planner", "add_event": "planner", "conflicts": "planner", "risk": "planner", "weekly_summary": "planner", "delete": "planner",
    "habit_add": "habit", "remaining_courses": "advisor", "plan_next_semester": "advisor", "check_prereq": "advisor",
    "split_project": "team", "allocate_tasks": "team", "delay_check": "team",
}

HELP_AR = ("أنا مساعدك. أقدر:\n"
           "• أرتبلك يومك وأقولك تبدأ بإيه («إيه أولوياتي النهارده؟» / «رتبلي يوم بكرة»)\n"
           "• أحجز مذاكرة قبل كويز أو امتحان («عندي كويز داتابيز يوم الخميس الساعة 10 وعاوز أذاكر»)\n"
           "• أعدّل الجدول لو محاضرة اتلغت أو جت مهمة مستعجلة\n"
           "• أضيف مهام ومواعيد وعادات، وأمسح بتأكيد منك\n"
           "• أقولك المتبقي من موادك، وأقترح مواد الترم الجاي، وأتأكد من المتطلبات\n"
           "• أقسّم مشروع الفريق وأوزّع المهام وأتابع التأخير\n"
           "• أنبّهك لو في ضغط أو خطر إرهاق، وأعملك ملخص أسبوعي\n"
           "كل تغيير بيتعرض عليك الأول وما بيتنفذش إلا بموافقتك.")
HELP_EN = ("I can:\n• plan your day and tell you what to start with (“what are my priorities today?”)\n• reserve study time before a quiz/exam\n"
           "• re-plan when a class is cancelled or an urgent task arrives\n• add tasks, events and habits, and delete with your confirmation\n"
           "• show remaining courses, suggest next term's courses, check prerequisites\n• split team projects, allocate tasks and track delays\n"
           "• warn you about pressure/burnout and write a weekly summary\nEvery change is shown first and only applied after you approve.")


def _last_awaiting(conn, uid: int) -> dict | None:
    row = q1(conn, "SELECT role,data FROM ai_messages WHERE user_id=? ORDER BY id DESC LIMIT 1", (uid,))
    if row and row["role"] == "assistant":
        return (jload(row["data"], {}) or {}).get("awaiting")
    return None


def _merge_awaiting(raw: str, today, aw: dict, nlu: NLUResult) -> NLUResult | None:
    """Treat a short reply as the answer to the pending question instead of a new request."""
    t = normalize(raw)
    ent = dict(aw.get("entities", {}))
    need = aw.get("need")
    strong_new = nlu.intent not in ("unknown", aw["intent"], "help") and nlu.confidence >= 0.9 and len(t.split()) > 3
    if strong_new:
        return None
    if need == "choice":
        m = re.fullmatch(r"\D*(\d{1,2})\D*", t)
        cands = aw.get("candidates") or ent.get("candidates") or []
        if not m or not 1 <= int(m.group(1)) <= len(cands):
            return None
        c = cands[int(m.group(1)) - 1]
        ent["choice"] = c.get("ref") or c.get("key") or c.get("id")
        if "ref" in c:
            ent["candidates"] = cands
        return NLUResult(aw["intent"], 1.0, ent, t)
    new = entities_of(raw, today)
    if need == "title":
        ent["title"] = (extract_title(raw) or raw.strip())[:200]
    for k, v in new.items():
        ent[k] = v
    if need in ("date", "datetime", "course") and not any(k in new for k in ("date", "time", "courses")):
        return None
    return NLUResult(aw["intent"], 1.0, ent, t)


def handle_message(conn: sqlite3.Connection, user: dict, text: str, lang: str, now: datetime) -> dict:
    text = (text or "").strip()[:1000]
    uid = user["id"]
    ctx = Ctx(conn, user, lang, now)
    l = ctx.l
    aw = _last_awaiting(conn, uid)  # read before storing the new message
    ex(conn, "INSERT INTO ai_messages(user_id,role,content,data,created_at) VALUES (?,?,?,?,?)", (uid, "user", text, None, fmt_dt(now)))
    nlu = parse(text, now.date())
    if aw:
        merged = _merge_awaiting(text, now.date(), aw, nlu)
        if merged:
            nlu = merged
    ctx.step("orchestrator", "thought", f"فهمت الطلب كـ «{nlu.intent}»", f"I read this as “{nlu.intent}”", intent=nlu.intent, confidence=nlu.confidence, entities=nlu.entities)
    if nlu.intent == "unknown" and ctx.settings().get("ai_llm_enabled") and llm.available():
        ctx.step("orchestrator", "action", "مفهمتش بالقواعد، فهسأل نموذج اللغة (بنص رسالتك بس، من غير أي بيانات تانية)", "Rules did not recognise it; asking the language model with your message text only")
        guess = llm.classify(text, now.date().isoformat())
        if guess:
            nlu = NLUResult(guess["intent"], 0.7, {**nlu.entities, **guess["entities"]}, nlu.text)
            ctx.step("orchestrator", "observation", f"النموذج صنّفه «{nlu.intent}»", f"The model classified it as “{nlu.intent}”")
    if nlu.intent == "unknown":
        res = Result(l("مفهمتش قصدك بالظبط. " + HELP_AR, "I did not quite get that. " + HELP_EN))
    elif nlu.intent == "help":
        res = Result(l(HELP_AR, HELP_EN))
    else:
        agent = ROUTES[nlu.intent]
        ctx.send("orchestrator", agent, nlu.intent, {}, f"هحوّل الطلب لوكيل {_agent_name(agent, 'ar')}", f"Routing to the {_agent_name(agent, 'en')} agent")
        if agent == "planner":
            res = planner_agent.handle(ctx, nlu.intent, nlu.entities, text)
        elif agent == "habit":
            res = habit_agent.handle(ctx, nlu.intent, nlu.entities, text)
        elif agent == "advisor":
            res = at_agents.handle_advisor(ctx, nlu.intent, nlu.entities, text)
        else:
            res = at_agents.handle_team(ctx, nlu.intent, nlu.entities, text)
    ctx.step(res.agent, "message", "جهزت الرد" + (" ومعاه اقتراح محتاج موافقتك" if res.drafts else ""), "Reply ready" + (" with a proposal that needs your approval" if res.drafts else ""))
    ids = [_store(conn, uid, nlu.intent, res.agent, d, ctx.trace, now) for d in res.drafts]
    data = {"intent": nlu.intent, "trace": ctx.trace, "proposal_ids": ids, "awaiting": res.awaiting, **res.data}
    mid = ex(conn, "INSERT INTO ai_messages(user_id,role,content,data,created_at) VALUES (?,?,?,?,?)", (uid, "assistant", res.reply, jdump(data), fmt_dt(now)))
    return {"id": mid, "reply": res.reply, "intent": nlu.intent, "trace": ctx.trace, "proposals": [proposal_view(conn, uid, i) for i in ids], "awaiting": bool(res.awaiting)}


def _agent_name(agent: str, lang: str) -> str:
    return {"planner": ("المخطط", "planner"), "habit": ("العادات", "habit"), "advisor": ("المرشد الأكاديمي", "academic advisor"), "team": ("الفريق", "team")}[agent][0 if lang == "ar" else 1]


def _store(conn, uid: int, intent: str, agent: str, d: Draft, trace: list[dict], now: datetime) -> int:
    destructive = d.destructive or any(a["type"] in DESTRUCTIVE for a in d.actions)
    return ex(conn, "INSERT INTO ai_proposals(user_id,intent,agent,title,summary,actions,options,destructive,status,trace,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
              (uid, intent, agent, d.title, d.summary, jdump(d.actions),
               jdump(d.options) if d.options else None, int(destructive), "pending", jdump(trace), fmt_dt(now)))


def proposal_view(conn, uid: int, pid: int) -> dict:
    p = q1(conn, "SELECT * FROM ai_proposals WHERE id=? AND user_id=?", (pid, uid))
    if p is None:
        return {}
    actions = jload(p["actions"], [])
    options = jload(p["options"], None)
    return {"id": p["id"], "intent": p["intent"], "agent": p["agent"], "title": p["title"], "summary": p["summary"], "status": p["status"],
            "destructive": bool(p["destructive"]), "created_at": p["created_at"],
            "actions": [_describe(a) for a in actions],
            "options": [{"id": o["id"], "title": o["title"], "summary": o["summary"], "actions": [_describe(a) for a in o["actions"]]} for o in options] if options else None,
            "editable": _editable(actions if not options else options[0]["actions"])}


def _describe(a: dict) -> dict:
    args = a.get("args", {})
    brief = {k: v for k, v in args.items() if k in ("title", "name", "start_at", "end_at", "due_at", "est_minutes", "priority", "kind", "date", "preferred_time", "duration_min", "codes", "days", "start", "id", "event_id", "project_id")}
    if a["type"] == "plan.apply":
        brief["blocks"] = [{"date": b["date"], "start_at": b["start_at"], "end_at": b["end_at"], "title": b["title"], "kind": b["kind"]} for b in args.get("blocks", [])]
    if a["type"] == "project.split_apply":
        brief["tasks"] = [{"title": t["title"], "phase": t["phase"], "due_at": t["due_at"], "est_minutes": t["est_minutes"]} for t in args["split"]["tasks"]]
    if a["type"] in ("project.allocate", "project.rebalance"):
        brief["changes"] = len(args.get("changes", []))
    return {"type": a["type"], "args": brief}


def _editable(actions: list[dict]) -> list[dict]:
    """Fields the student may adjust before accepting (shown as inputs in the UI)."""
    out = []
    for i, a in enumerate(actions):
        f = {"task.create": ["title", "due_at", "est_minutes", "priority"], "event.create": ["title", "start_at", "end_at"], "habit.create": ["name", "preferred_time", "duration_min"]}.get(a["type"])
        if f:
            out.append({"index": i, "type": a["type"], "fields": f, "values": {k: a["args"].get(k) for k in f}})
    return out


def history(conn, uid: int, limit: int = 40) -> list[dict]:
    rows = q(conn, "SELECT * FROM ai_messages WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, limit))[::-1]
    out = []
    for r in rows:
        d = jload(r["data"], {}) or {}
        out.append({"id": r["id"], "role": r["role"], "content": r["content"], "created_at": r["created_at"],
                    "trace": d.get("trace"), "proposals": [proposal_view(conn, uid, i) for i in d.get("proposal_ids", [])] if r["role"] == "assistant" else []})
    return out
