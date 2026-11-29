"""Academic advisor glue: DB rows -> StudentRecord -> pure rules. Suggests and validates only; it never
registers anything (the final decision belongs to the official regulation and the human advisor)."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Optional

from .academic.advisor import AdvisorService
from .academic.domain import Attempt, Season, Status, StudentRecord, Term
from .academic.regulation import GRADE_BANDS
from .catalog_store import load_catalog, regulation_info
from .db import ex, q, q1
from .texts import L
from .timeutil import fmt_date

LETTER_POINTS = {b.letter: b.points for b in GRADE_BANDS}
DISCLAIMER = {
    "ar": "الاقتراحات هنا استرشادية فقط ومبنية على لائحة الكلية المسجلة في النظام. القرار النهائي للتسجيل للائحة الرسمية والمرشد الأكاديمي.",
    "en": "Suggestions are guidance only, based on the regulation stored in the system. The final registration decision rests with the official regulation and your academic advisor.",
}


class AcademicError(Exception):
    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.code, self.status = code, status


def current_term(d: date) -> Term:
    if d.month >= 9:
        return Term(d.year, Season.FALL)
    if d.month == 1:
        return Term(d.year - 1, Season.FALL)
    return Term(d.year, Season.SPRING if d.month <= 5 else Season.SUMMER)


def next_term(t: Term) -> Term:
    if t.season is Season.FALL:
        return Term(t.year + 1, Season.SPRING)
    if t.season is Season.SPRING:
        return Term(t.year, Season.FALL)
    return Term(t.year, Season.FALL)


def term_label(year: int, season: int, lang: str) -> str:
    l = L(lang)
    name = {1: l("ربيع", "Spring"), 2: l("صيف", "Summer"), 3: l("خريف", "Fall")}[season]
    return f"{name} {year}"


class AcademicService:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.catalog = load_catalog(conn)
        self.advisor = AdvisorService(self.catalog)

    # ---------------------------------------------------------------- data in/out
    def profile(self, user_id: int) -> dict:
        row = q1(self.conn, "SELECT * FROM academic_profiles WHERE user_id=?", (user_id,))
        return row or {"user_id": user_id, "program_code": None, "university_id": None, "updated_at": None}

    def set_profile(self, user_id: int, program: Optional[str], university_id: Optional[str], today: date) -> None:
        if program is not None and program not in self.catalog.programs:
            raise AcademicError("UNKNOWN_PROGRAM")
        ex(self.conn, "INSERT INTO academic_profiles(user_id,program_code,university_id,updated_at) VALUES (?,?,?,?) "
                      "ON CONFLICT(user_id) DO UPDATE SET program_code=excluded.program_code, university_id=excluded.university_id, updated_at=excluded.updated_at",
           (user_id, program, university_id, fmt_date(today)))

    def records(self, user_id: int) -> list[dict]:
        return q(self.conn, "SELECT * FROM student_courses WHERE user_id=? ORDER BY term_year, term_season, course_code", (user_id,))

    def upsert_record(self, user_id: int, code: str, year: int, season: int, status: str, letter: Optional[str]) -> int:
        if code not in self.catalog.courses:
            raise AcademicError("UNKNOWN_COURSE")
        if season not in (1, 2, 3) or not (2000 <= year <= 2100):
            raise AcademicError("BAD_TERM")
        try:
            st = Status(status)
        except ValueError:
            raise AcademicError("BAD_STATUS") from None
        # A course already passed in another term is not recorded again (grade improvement is checked separately).
        if st is not Status.WITHDRAWN:
            dup = self.conn.execute("SELECT 1 FROM student_courses WHERE user_id=? AND course_code=? AND status='passed' "
                                    "AND NOT (term_year=? AND term_season=?)", (user_id, code, year, season)).fetchone()
            if dup:
                raise AcademicError("ALREADY_PASSED")
        points: Optional[float] = None
        if st is Status.PASSED:
            if letter not in LETTER_POINTS or LETTER_POINTS[letter] < 1.0:
                raise AcademicError("BAD_LETTER_FOR_PASS")
            points = LETTER_POINTS[letter]
        elif st is Status.FAILED:
            letter, points = "F", 0.0
        else:
            letter = None
        return ex(self.conn,
                  "INSERT INTO student_courses(user_id,course_code,term_year,term_season,status,letter,grade_points) VALUES (?,?,?,?,?,?,?) "
                  "ON CONFLICT(user_id,course_code,term_year,term_season) DO UPDATE SET status=excluded.status, letter=excluded.letter, grade_points=excluded.grade_points",
                  (user_id, code, year, season, st.value, letter, points))

    def delete_record(self, user_id: int, record_id: int) -> bool:
        return self.conn.execute("DELETE FROM student_courses WHERE id=? AND user_id=?", (record_id, user_id)).rowcount > 0

    def student(self, user_id: int) -> StudentRecord:
        prof = self.profile(user_id)
        if not prof["program_code"]:
            raise AcademicError("NO_PROGRAM", 409)
        attempts = tuple(
            Attempt(r["course_code"], Term(r["term_year"], Season(r["term_season"])), Status(r["status"]), r["grade_points"])
            for r in self.records(user_id)
        )
        return StudentRecord(user_id, prof["program_code"], attempts)

    def wishlist(self, user_id: int) -> list[str]:
        return [r["course_code"] for r in q(self.conn, "SELECT course_code FROM wishlist_courses WHERE user_id=? ORDER BY course_code", (user_id,))]

    def set_wishlist(self, user_id: int, codes: list[str]) -> list[str]:
        codes = sorted({c for c in codes})
        for c in codes:
            if c not in self.catalog.courses:
                raise AcademicError("UNKNOWN_COURSE")
        self.conn.execute("DELETE FROM wishlist_courses WHERE user_id=?", (user_id,))
        for c in codes:
            self.conn.execute("INSERT INTO wishlist_courses(user_id,course_code) VALUES (?,?)", (user_id, c))
        return codes

    # ---------------------------------------------------------------- views
    def _course(self, code: str, lang: str) -> dict:
        c = self.catalog.course(code)
        return {"code": c.code, "name": c.name, "credits": c.credits, "prerequisites": list(c.prerequisites)}

    def overview(self, user_id: int, lang: str) -> dict:
        l = L(lang)
        prof = self.profile(user_id)
        info = regulation_info(self.conn)
        base = {"profile": prof, "regulation": {"source": info.get("source"), "updated_at": info.get("updated_at"), "version": info.get("version")},
                "disclaimer": DISCLAIMER[l.lang]}
        if not prof["program_code"]:
            return {**base, "ready": False}
        stu = self.student(user_id)
        st = self.advisor.standing(stu)
        rem = self.advisor.remaining_plan(stu)
        program = self.catalog.program(prof["program_code"])
        t = self.advisor.transcript(stu)
        terms = []
        for pt in program.terms:
            slots = []
            for s in pt.slots:
                if s.course_code:
                    code = s.course_code
                    state = "passed" if code in t.passed_codes else "in_progress" if code in t.in_progress_codes else "failed" if code in t.failed_codes else "todo"
                    slots.append({"code": code, "name": self.catalog.course(code).name, "credits": s.credits, "state": state})
                else:
                    slots.append({"code": None, "pool": s.pool, "name": s.label, "credits": s.credits, "state": "elective"})
            terms.append({"level": pt.level, "semester": pt.semester, "credits": pt.credits, "slots": slots})
        d = st.dismissal
        return {**base, "ready": True, "program": {"code": program.code, "name": program.name, "total_hours": program.total_hours},
                "standing": {"cgpa": st.cgpa, "passed_credits": st.passed_credits, "remaining_credits": st.remaining_credits,
                             "level": st.level, "designation": st.designation, "max_credits": st.max_credits_regular,
                             "graduated": st.graduated, "progress_pct": round(100 * min(st.passed_credits, program.total_hours) / program.total_hours),
                             "on_probation": d.on_probation, "dismissed": d.dismissed, "dismissal_reasons": [str(r) for r in d.reasons]},
                "remaining": {"courses": [self._course(c, lang) for c in rem.remaining_courses], "in_progress": list(rem.in_progress),
                              "open_elective_slots": dict(rem.open_elective_slots)},
                "terms": terms,
                "passed_codes": sorted(t.passed_codes), "in_progress_codes": sorted(t.in_progress_codes),
                "summer_training": {"ok": self.advisor.can_start_summer_training(stu).ok},
                "prerequisite_gaps": [list(g) if not isinstance(g, str) else g for g in self.catalog.prerequisite_gaps(prof["program_code"])]}

    def catalog_view(self, program: Optional[str] = None) -> dict:
        courses = [{"code": c.code, "name": c.name, "credits": c.credits, "prerequisites": list(c.prerequisites)} for c in self.catalog.courses.values()]
        pools = {}
        if program:
            pools = {k: list(v) for k, v in self.catalog.program(program).elective_pools.items()}
        return {"courses": courses, "programs": [{"code": p.code, "name": p.name, "total_hours": p.total_hours} for p in self.catalog.programs.values()],
                "elective_pools": pools}

    # ---------------------------------------------------------------- smart planning
    def _unlock_counts(self, program) -> dict[str, int]:
        direct: dict[str, set[str]] = {}
        for c in self.catalog.courses.values():
            for p in c.prerequisites:
                direct.setdefault(p, set()).add(c.code)
        plan = set(program.fixed_course_codes)

        def reach(code: str, seen: set[str]) -> None:
            for d in direct.get(code, ()):
                if d in plan and d not in seen:
                    seen.add(d)
                    reach(d, seen)

        out = {}
        for code in plan:
            s: set[str] = set()
            reach(code, s)
            out[code] = len(s)
        return out

    def scenarios(self, user_id: int, lang: str, *, summer: bool = False, graduating: bool = False) -> dict:
        l = L(lang)
        stu = self.student(user_id)
        program = self.catalog.program(stu.program_code)
        t = self.advisor.transcript(stu)
        st = self.advisor.standing(stu)
        base = self.advisor.suggest_next_term(stu, summer=summer, graduating=graduating)
        limit = base.max_credits
        cfg = self.advisor.cfg
        taken = t.passed_codes | t.in_progress_codes
        todo = [c for c in program.fixed_course_codes if c not in taken]
        eligible = [c for c in todo if not self.advisor._blockers(program, t, c)[1]]
        unlock = self._unlock_counts(program)
        order = {c: i for i, c in enumerate(program.fixed_course_codes)}
        wish = set(self.wishlist(user_id))

        def reason(code: str, mode: str) -> dict:
            if code in t.failed_codes:
                return {"code": "RETAKE", "text": l("إعادة مادة رسبت فيها، وبتتحسب بآخر درجة (حد أقصى B)", "Retake of a failed course; only the last grade counts (capped at B)")}
            pos = program.plan_position(code)
            n = unlock.get(code, 0)
            if mode == "requirements" and n:
                return {"code": "UNLOCKS", "unlocks": n, "text": l(f"بتفتح {n} مواد بعدها في الخطة", f"Unlocks {n} later plan courses")}
            return {"code": "PLAN_ORDER", "text": l(f"في خطة المستوى {pos[0]} الفصل {pos[1]}", f"In plan level {pos[0]}, semester {pos[1]}") if pos else ""}

        def pick(ranking: list[str], cap: int, mode: str) -> dict:
            chosen, total = [], 0
            for code in ranking:
                cr = self.catalog.course(code).credits
                if len(chosen) >= cfg.max_courses_per_term or total + cr > cap:
                    continue
                chosen.append({**self._course(code, lang), "reason": reason(code, mode), "wished": code in wish})
                total += cr
            return {"courses": chosen, "total_credits": total, "max_credits": limit}

        def key_plan(c: str):
            return (c not in t.failed_codes, order[c])

        def key_req(c: str):
            return (c not in t.failed_codes, -unlock.get(c, 0), order[c])

        def key_wish(c: str):
            return (c not in wish, ) + key_plan(c)

        light_cap = min(limit, max(cfg.min_regular_credits, 12)) if not summer else min(limit, 6)
        out = [
            {"id": "balanced", "title": l("متوازنة (حسب الخطة)", "Balanced (follow the plan)"),
             "summary": l("بتمشي على ترتيب الخطة وبتبدأ بالإعادة لو فيه.", "Follows the plan order, retakes first."),
             **pick(sorted(eligible, key=key_plan), limit, "plan")},
            {"id": "light", "title": l("حمل أخف", "Lighter load"),
             "summary": l(f"سقف {light_cap} ساعة عشان تقلل الضغط.", f"Capped at {light_cap} credit hours to reduce pressure."),
             **pick(sorted(eligible, key=key_plan), light_cap, "plan")},
            {"id": "requirements", "title": l("التركيز على المتطلبات", "Requirements focus"),
             "summary": l("بتقدم المواد اللي بتفتح أكبر عدد من المواد التانية عشان ما تتأخرش.", "Puts first the courses that unlock the most later ones so you do not fall behind."),
             **pick(sorted(eligible, key=key_req), limit, "requirements")},
        ]
        if wish & set(eligible):
            out.append({"id": "wishlist", "title": l("اختياراتي أولًا", "My picks first"),
                        "summary": l("بتحط المواد اللي اخترتها الأول طالما مسموحة.", "Puts the courses you chose first when they are allowed."),
                        **pick(sorted(eligible, key=key_wish), limit, "plan")})
        notes = []
        if st.dismissal.dismissed:
            notes.append(l("حالتك الأكاديمية محتاجة مراجعة المرشد قبل أي تسجيل.", "Your standing needs advisor review before any registration."))
        elif st.dismissal.on_probation:
            notes.append(l("أنت على إنذار أكاديمي، فالحمل الأخف غالبًا أنسب.", "You are on academic probation, so the lighter load is usually safer."))
        return {
            "term": term_label(*self._next_term_parts(), lang),
            "summer": summer, "max_credits": limit, "scenarios": out, "notes": notes,
            "blocked": [{"code": b.code, "name": self.catalog.course(b.code).name, "missing_prerequisites": list(b.missing_prerequisites), "reasons": list(b.reasons)} for b in base.blocked],
            "elective_options": {k: list(v) for k, v in base.elective_options.items()},
            "open_elective_slots": dict(base.open_elective_slots),
            "disclaimer": DISCLAIMER[l.lang],
        }

    def _next_term_parts(self) -> tuple[int, int]:
        from .timeutil import now_local
        t = next_term(current_term(now_local().date()))
        return t.year, int(t.season)

    def validate(self, user_id: int, codes: list[str], lang: str, *, summer: bool = False, graduating: bool = False, allow_improvement: bool = False) -> dict:
        l = L(lang)
        stu = self.student(user_id)
        chk = self.advisor.validate_registration(stu, codes, summer=summer, graduating=graduating, allow_improvement=allow_improvement)
        return {"ok": chk.ok, "total_credits": chk.total_credits, "max_credits": chk.max_credits,
                "violations": [{"code": v.code, "severity": v.severity, "course": v.course, "detail": dict(v.detail), "text": violation_text(l, v)} for v in chk.violations],
                "disclaimer": DISCLAIMER[l.lang]}

    def prereq(self, user_id: int, code: str, lang: str) -> dict:
        stu = self.student(user_id)
        missing = self.advisor.missing_prerequisites(stu, code)
        return {"course": self._course(code, lang), "missing": list(missing), "ok": not missing}


def violation_text(l: L, v) -> str:
    c, course = v.code, v.course or ""
    d = dict(v.detail)
    table = {
        "DUPLICATE_COURSE": l(f"{course} مكررة في القائمة", f"{course} appears twice"),
        "UNKNOWN_COURSE": l(f"{course} مش موجودة في الكتالوج", f"{course} is not in the catalog"),
        "ALREADY_PASSED": l(f"{course} ناجح فيها بالفعل", f"You already passed {course}"),
        "ALREADY_IN_PROGRESS": l(f"{course} شغالة معاك الفصل ده", f"{course} is already in progress"),
        "IMPROVEMENT_CAP_EXCEEDED": l("تعدّيت حد ساعات التحسين (9 ساعات)", "Improvement hours exceed the cap (9 hours)"),
        "PREREQ_MISSING": l(f"{course} محتاجة مواد لسه ماتنجحتش: {', '.join(d.get('missing', []))}", f"{course} needs prerequisites not yet passed: {', '.join(d.get('missing', []))}"),
        "GRAD_PROJECT_HOURS": l(f"{course} محتاج 97 ساعة ناجحة على الأقل", f"{course} needs at least 97 passed hours"),
        "NOT_IN_PROGRAM_PLAN": l(f"{course} مش في خطة برنامجك", f"{course} is not in your program plan"),
        "ELECTIVE_POOL_FULL": l("عدد الاختياريات زاد عن المتاح في المجموعة دي", "More electives than available slots in this group"),
        "DISMISSAL_REVIEW_REQUIRED": l("حالتك محتاجة مراجعة المرشد قبل التسجيل", "Your standing requires advisor review before registering"),
        "CREDITS_EXCEEDED": l("مجموع الساعات أكبر من الحد المسموح", "Total credit hours exceed your limit"),
        "BELOW_MIN_CREDITS": l("مجموع الساعات أقل من الحد الأدنى", "Total credit hours are below the minimum"),
        "TOO_MANY_COURSES": l("عدد المواد أكبر من المسموح (7)", "More courses than allowed (7)"),
    }
    return table.get(c, c)
