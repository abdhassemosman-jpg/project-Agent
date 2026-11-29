"""Academic advisor agent (suggests, never registers) and team-project agent (split, allocate, delays)."""

from __future__ import annotations

from ..academic_svc import AcademicError, DISCLAIMER
from ..team_db import TeamError
from ..timeutil import parse_dt
from .common import ask
from .core import Ctx, Draft, PermissionOff, Result, call
from .nlu import W, normalize
from .tools import similarity

ADV, TEAM = "advisor", "team"


def _off(ctx: Ctx, p: PermissionOff, agent: str) -> Result:
    return Result(ctx.l(f"صلاحية «{p.code}» مقفولة للمساعد في الإعدادات.", f"The “{p.code}” permission is off for the assistant in Settings."), agent=agent)


# ---------------------------------------------------------------------------------- advisor
def handle_advisor(ctx: Ctx, intent: str, e: dict, raw: str) -> Result:
    l = ctx.l
    try:
        if intent == "check_prereq" and not e.get("courses"):
            text, aw = ask(ctx, ADV, intent, e, "course", "أنهي مادة؟ اكتب كودها (مثلًا: AI224).", "Which course? Type its code (e.g. AI224).")
            return Result(text, awaiting=aw, agent=ADV)
        ctx.step(ADV, "thought", "هقرا ملفك الأكاديمي والخطة المسجلة في النظام وأحسب بالكود (مش بالذكاء الاصطناعي)", "I will read your academic profile and the stored plan and compute with plain code, not the LLM")
        ov = call(ctx, ADV, "academic.overview")
        if not ov["ready"]:
            return Result(l("لسه مختارتش برنامجك ومسجلتش موادك. افتح صفحة «المرشد الأكاديمي» واختار البرنامج وضيف المواد اللي خلصتها، وبعدها اسألني تاني.",
                            "You have not chosen a program or entered your courses yet. Open the Academic Advisor page, pick your program and add finished courses, then ask me again."), agent=ADV)
        if intent == "remaining_courses":
            return _remaining(ctx, ov)
        if intent == "check_prereq":
            return _prereq(ctx, e["courses"])
        return _next_term(ctx, ov)
    except PermissionOff as p:
        return _off(ctx, p, ADV)
    except AcademicError as ex:
        return Result(l(f"مقدرش أكمل: {ex.code}", f"Cannot continue: {ex.code}"), agent=ADV)


def _remaining(ctx: Ctx, ov: dict) -> Result:
    l, st = ctx.l, ov["standing"]
    rem = ov["remaining"]
    lines = [l(f"أنت في برنامج {ov['program']['name']}، المستوى {st['level']} ({st['designation']}).", f"You are in {ov['program']['name']}, level {st['level']} ({st['designation']})."),
             l(f"• الساعات الناجحة: {st['passed_credits']} من {ov['program']['total_hours']} (باقي {st['remaining_credits']})، وتقدمك {st['progress_pct']}%.", f"• Passed hours: {st['passed_credits']} of {ov['program']['total_hours']} ({st['remaining_credits']} left), {st['progress_pct']}% done."),
             l(f"• المعدل التراكمي: {st['cgpa']:.2f}" if st["cgpa"] is not None else "• لسه مفيش معدل تراكمي", f"• CGPA: {st['cgpa']:.2f}" if st["cgpa"] is not None else "• No CGPA yet"),
             l(f"• أقصى ساعات للفصل: {st['max_credits']}", f"• Maximum credit hours per term: {st['max_credits']}")]
    codes = [c["code"] for c in rem["courses"]]
    if codes:
        lines.append(l(f"• مواد الخطة المتبقية ({len(codes)}): " + "، ".join(codes[:14]) + (" …" if len(codes) > 14 else ""), f"• Remaining plan courses ({len(codes)}): " + ", ".join(codes[:14]) + (" …" if len(codes) > 14 else "")))
    open_slots = {k: v for k, v in rem["open_elective_slots"].items() if v}
    if open_slots:
        lines.append(l("• اختياريات لسه متختارتش: " + "، ".join(f"{k}: {v}" for k, v in open_slots.items()), "• Electives still to choose: " + ", ".join(f"{k}: {v}" for k, v in open_slots.items())))
    if st["on_probation"]:
        lines.append(l("⚠ معدلك أقل من 2.00 (إنذار أكاديمي). كلّم المرشد قبل التسجيل.", "⚠ Your CGPA is below 2.00 (academic probation). Talk to your advisor before registering."))
    if st["dismissed"]:
        lines.append(l("⚠ حالتك محتاجة مراجعة المرشد (شروط الفصل).", "⚠ Your standing needs advisor review (dismissal criteria)."))
    lines.append(ov["disclaimer"])
    return Result("\n".join(lines), data={"standing": st}, agent=ADV)


def _prereq(ctx: Ctx, codes: list[str]) -> Result:
    l = ctx.l
    lines = []
    for code in codes[:4]:
        try:
            p = call(ctx, ADV, "academic.prereq", code=code)
        except Exception:
            lines.append(l(f"{code} مش موجودة في الكتالوج.", f"{code} is not in the catalog."))
            continue
        name = p["course"]["name"]
        if p["ok"]:
            lines.append(l(f"✔ {code} ({name}): المتطلبات السابقة كلها ناجح فيها.", f"✔ {code} ({name}): all prerequisites are passed."))
        else:
            lines.append(l(f"✘ {code} ({name}): لازم الأول تنجح في {'، '.join(p['missing'])}.", f"✘ {code} ({name}): you must first pass {', '.join(p['missing'])}."))
        v = call(ctx, ADV, "academic.validate", codes=[code])
        for x in v["violations"]:
            if x["code"] not in ("PREREQ_MISSING", "BELOW_MIN_CREDITS"):
                lines.append("   – " + x["text"])
    lines.append(DISCLAIMER[l.lang])
    return Result("\n".join(lines), agent=ADV)


def _next_term(ctx: Ctx, ov: dict) -> Result:
    l = ctx.l
    sc = call(ctx, ADV, "academic.scenarios")
    lines = [l(f"ده اقتراحي لتسجيل {sc['term']} (الحد الأقصى ليك {sc['max_credits']} ساعة). كلها اقتراحات، أنا مش بسجّل أي حاجة:", f"Here are suggestions for {sc['term']} (your maximum is {sc['max_credits']} hours). They are only suggestions; I do not register anything:")]
    options = []
    for s in sc["scenarios"]:
        lines.append(f"\n◆ {s['title']} — {s['total_credits']} {l('ساعة', 'h')}")
        for c in s["courses"]:
            lines.append(f"   • {c['code']} {c['name']} ({c['credits']}) — {c['reason']['text']}")
        options.append({"id": s["id"], "title": s["title"], "summary": s["summary"], "actions": [{"type": "wishlist.set", "args": {"codes": [c["code"] for c in s["courses"]]}}]})
    for n in sc["notes"]:
        lines.append("⚠ " + n)
    if sc["blocked"]:
        lines.append(l("مواد مقفولة بسبب متطلبات ناقصة: ", "Blocked by missing prerequisites: ") + "، ".join(f"{b['code']} ({'+'.join(b['missing_prerequisites'])})" for b in sc["blocked"][:6]))
    lines.append(sc["disclaimer"])
    draft = Draft(l("حفظ سيناريو التسجيل في قايمتي", "Save a registration scenario to my list"), l("بيتحفظ في «موادي المختارة» للمراجعة، مش تسجيل رسمي", "Saved to “my picks” for review, not an official registration"),
                  options[0]["actions"], options=options)
    return Result("\n".join(lines), [draft], {"term": sc["term"]}, agent=ADV)


# ---------------------------------------------------------------------------------- team
def _pick_project(ctx: Ctx, e: dict, raw: str, intent: str):
    l = ctx.l
    projects = call(ctx, TEAM, "projects.list")
    if not projects:
        return None, Result(l("مفيش مشاريع لسه. اعمل مشروع من صفحة «مشاريع الفريق» وبعدين اطلب مني أقسمه.", "You have no projects yet. Create one on the Team Projects page, then ask me to split it."), agent=TEAM)
    if e.get("choice") is not None:
        hit = [p for p in projects if p["id"] == e["choice"]]
        if hit:
            return hit[0], None
    ranked = sorted(((similarity(raw, p["name"]), p) for p in projects), key=lambda x: -x[0])
    if ranked[0][0] >= 0.5 and (len(ranked) == 1 or ranked[0][0] > ranked[1][0]):
        return ranked[0][1], None
    if len(projects) == 1:
        return projects[0], None
    names = "\n".join(f"{i}. {p['name']}" for i, p in enumerate(projects, 1))
    text, aw = ask(ctx, TEAM, intent, e, "choice", "أنهي مشروع؟ اكتب رقمه:\n" + names, "Which project? Reply with its number:\n" + names, candidates=[{"id": p["id"]} for p in projects])
    return None, Result(text, awaiting=aw, agent=TEAM)


def handle_team(ctx: Ctx, intent: str, e: dict, raw: str) -> Result:
    l = ctx.l
    try:
        proj, ask_res = _pick_project(ctx, e, raw, intent)
        if ask_res:
            return ask_res
        pid = proj["id"]
        if intent == "split_project":
            return _split(ctx, pid)
        if intent == "allocate_tasks":
            return _allocate(ctx, pid)
        return _delays(ctx, pid)
    except PermissionOff as p:
        return _off(ctx, p, TEAM)
    except TeamError as ex:
        msg = {"OWNER_ONLY": ("بس صاحب المشروع يقدر يقسّمه.", "Only the project owner can do this."), "PROJECT_NOT_FOUND": ("المشروع مش موجود.", "Project not found.")}.get(ex.code, (ex.code, ex.code))
        return Result(l(*msg), agent=TEAM)


def _split(ctx: Ctx, pid: int) -> Result:
    l = ctx.l
    ctx.step(TEAM, "thought", "هقسم المشروع لمراحل ومهام ليها اعتماديات ومواعيد بترجع من ميعاد التسليم", "I will split the project into phases and tasks with dependencies and deadlines planned backwards from the delivery date")
    summ = call(ctx, TEAM, "projects.summary", project_id=pid)
    if any(t["status"] != "not_started" for t in summ["tasks"]):
        return Result(l("المشروع بدأ فيه شغل فعلًا، فمش هغيّر تقسيمه. تقدر تطلب «وزّع المهام» أو تعدّل يدويًا.", "Work has already started on this project, so I will not re-split it. Ask me to allocate tasks or edit them manually."), agent=TEAM)
    res = call(ctx, TEAM, "projects.split", project_id=pid)
    lines = [l(f"قسمت «{summ['name']}» (نوعه: {res['type']}) لـ {len(res['tasks'])} مهمة في {len({t['phase'] for t in res['tasks']})} مراحل:", f"Split “{summ['name']}” ({res['type']}) into {len(res['tasks'])} tasks across {len({t['phase'] for t in res['tasks']})} phases:")]
    for t in res["tasks"]:
        due = parse_dt(t["due_at"])
        deps = ", ".join(str(d + 1) for d in t["depends_on"])
        lines.append(f"{t['idx'] + 1}. [{t['phase']}] {t['title']} — {l.duration(t['est_minutes'])} — {l.date(due.date())}" + (l(f" (بعد: {deps})", f" (after: {deps})") if deps else ""))
    if res["tight_deadline"]:
        lines.append(l("⚠ الميعاد النهائي قريب (أقل من أسبوع)، فالمواعيد ضيقة جدًا.", "⚠ The deadline is under a week away, so the schedule is very tight."))
    if summ["tasks"]:
        lines.append(l("ملحوظة: المهام الحالية (لسه ما بدأتش) هتتبدل بالتقسيم ده.", "Note: the current (not started) tasks will be replaced by this split."))
    return Result("\n".join(lines), [Draft(l("اعتماد تقسيم المشروع", "Apply the project split"), l(f"{len(res['tasks'])} مهمة", f"{len(res['tasks'])} tasks"), [{"type": "project.split_apply", "args": {"project_id": pid, "split": res}}])], agent=TEAM)


def _allocate(ctx: Ctx, pid: int) -> Result:
    l = ctx.l
    summ = call(ctx, TEAM, "projects.summary", project_id=pid)
    if not summ["tasks"]:
        return Result(l("المشروع من غير مهام. اطلب مني الأول «قسّم المشروع».", "The project has no tasks yet. Ask me to split the project first."), agent=TEAM)
    unassigned = [t for t in summ["tasks"] if t["assignee_id"] is None and t["status"] == "not_started"]
    ctx.step(TEAM, "thought", "هوزع المهام حسب المهارات والوقت المتاح وجدول كل عضو (من غير ما أعرض جداولهم لحد)", "I will allocate by skills, free time and each member's schedule, without revealing anyone's calendar")
    if unassigned:
        res = call(ctx, TEAM, "projects.allocate", project_id=pid)
        kind, title = "project.allocate", l("اقتراح توزيع المهام (محتاج موافقة الأعضاء)", "Task allocation proposal (needs member approval)")
    else:
        res = call(ctx, TEAM, "projects.rebalance", project_id=pid)
        kind, title = "project.rebalance", l("اقتراح إعادة توازن (محتاج موافقة الأعضاء)", "Rebalance proposal (needs member approval)")
    if not res["changes"]:
        return Result(l("كل المهام موزعة والأحمال متوازنة، مفيش حاجة أغيرها.", "Everything is assigned and loads are balanced; nothing to change."), agent=TEAM)
    names = {m["user_id"]: m for m in summ["members"]}
    titles = {t["id"]: t["title"] for t in summ["tasks"]}
    lines = [l("اقتراح التوزيع:", "Proposed allocation:")]
    for c in res["changes"]:
        m = names.get(c["to"], {"name": "?"})
        lines.append(f"• {titles.get(c['task_id'], '?')} → {m['name']}")
    shares = {m["user_id"]: m["load_pct"] is not None for m in summ["members"]}
    after = [f"{names[u]['name']} {v['load_pct']}%" for u, v in res.get("summary", {}).items() if shares.get(u) and u in names]
    if after:
        lines.append(l("الحمل المتوقع بعد التوزيع (للأعضاء اللي مفعّلين مشاركة الإتاحة): ", "Expected load after allocation (members who share availability): ") + "، ".join(after))
    lines.append(l("بعد موافقتك بيتبعت الاقتراح للأعضاء المتأثرين وبيتنفذ لما يوافقوا. لو حد رفض هعيد التوزيع من غيره (حتى 3 جولات).", "After you accept, the proposal goes to the affected members and applies once they approve. If someone refuses I re-plan without them (up to 3 rounds)."))
    return Result("\n".join(lines), [Draft(title, l(f"{len(res['changes'])} تغيير", f"{len(res['changes'])} changes"), [{"type": kind, "args": {"project_id": pid, "changes": res["changes"], "rationale": res["rationale"]}}])], agent=TEAM)


def _delays(ctx: Ctx, pid: int) -> Result:
    l = ctx.l
    s = call(ctx, TEAM, "projects.summary", project_id=pid)
    titles = {t["id"]: t["title"] for t in s["tasks"]}
    lines = [l(f"مشروع «{s['name']}»: التقدم {s['progress_pct']}% والمتوقع {s['expected_pct']}%، وباقي {s['days_left']} يوم.", f"Project “{s['name']}”: progress {s['progress_pct']}% vs expected {s['expected_pct']}%, {s['days_left']} days left.")]
    text = {"OVERDUE": ("متأخرة", "overdue"), "NOT_STARTED_SOON": ("ميعادها قرّب ولسه ما بدأتش", "due soon, not started"), "UNASSIGNED": ("من غير مسؤول", "unassigned"),
            "ASSIGNEE_OVERLOADED": ("المسؤول عنها عليه حمل زيادة", "assignee overloaded"), "BLOCKED_BY_DELAY": ("متوقفة بسبب تأخير مهمة قبلها", "blocked by an earlier delay")}
    for i in s["delays"][:10]:
        lines.append(f"• {titles.get(i['task_id'], '?')}: " + "، ".join(l(*text[c]) for c in i["codes"]))
    if not s["delays"]:
        lines.append(l("مفيش تأخير ظاهر دلوقتي.", "No delays right now."))
    if s["deadline_at_risk"]:
        lines.append(l("⚠ ميعاد التسليم النهائي في خطر.", "⚠ The final deadline is at risk."))
    drafts = []
    if s["delays"]:
        res = call(ctx, TEAM, "projects.rebalance", project_id=pid)
        if res["changes"]:
            names = {m["user_id"]: m["name"] for m in s["members"]}
            lines.append(l("اقتراح لإعادة التوزيع:", "Suggested redistribution:"))
            lines += [f"• {titles.get(c['task_id'], '?')} → {names.get(c['to'], '?')}" for c in res["changes"]]
            drafts.append(Draft(l("إعادة توزيع بسبب التأخير (محتاج موافقة الأعضاء)", "Redistribute due to delays (needs member approval)"), l(f"{len(res['changes'])} تغيير", f"{len(res['changes'])} changes"),
                                [{"type": "project.rebalance", "args": {"project_id": pid, "changes": res["changes"], "rationale": res["rationale"]}}]))
    return Result("\n".join(lines), drafts, agent=TEAM)
