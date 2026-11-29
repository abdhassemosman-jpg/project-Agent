"""AdvisorService: joins the catalog, a student's record and the pure rules.

The service only *suggests and validates*. It never registers anything, and the final academic
decision stays with the official regulation / the academic advisor (guide p.35).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from . import rules
from .catalog import Catalog, Program
from .domain import Decision, StudentRecord
from .regulation import DEFAULT_CONFIG, RegulationConfig
from .rules import DismissalCheck
from .transcript import Transcript



# --------------------------------------------------------------------------- result types

@dataclass(frozen=True)
class Standing:
    cgpa: float | None
    passed_credits: int
    remaining_credits: int
    level: int
    designation: str
    max_credits_regular: int
    graduated: bool
    dismissal: DismissalCheck


@dataclass(frozen=True)
class RemainingPlan:
    remaining_courses: tuple[str, ...]  # fixed plan courses not passed and not in progress, plan order
    in_progress: tuple[str, ...]
    open_elective_slots: Mapping[str, int]  # pool -> slots still to fill (GEN excluded)


@dataclass(frozen=True)
class SuggestedCourse:
    code: str
    name: str
    credits: int
    reason: str  # "RETAKE" or "PLAN_L{level}S{semester}"


@dataclass(frozen=True)
class BlockedCourse:
    code: str
    missing_prerequisites: tuple[str, ...]
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class TermSuggestion:
    courses: tuple[SuggestedCourse, ...]
    total_credits: int
    max_credits: int
    elective_options: Mapping[str, tuple[str, ...]]  # eligible elective courses; the student chooses
    open_elective_slots: Mapping[str, int]
    blocked: tuple[BlockedCourse, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class Violation:
    code: str
    severity: str  # "error" blocks the registration, "warning" needs a human look
    course: str | None = None
    detail: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RegistrationCheck:
    ok: bool
    total_credits: int
    max_credits: int
    violations: tuple[Violation, ...]


# --------------------------------------------------------------------------- service

class AdvisorService:
    def __init__(self, catalog: Catalog, cfg: RegulationConfig = DEFAULT_CONFIG):
        self.catalog = catalog
        self.cfg = cfg

    # ------------------------------------------------------------------ building blocks
    def transcript(self, student: StudentRecord) -> Transcript:
        return Transcript(student.attempts, self.catalog)

    def _program(self, student: StudentRecord) -> Program:
        return self.catalog.program(student.program_code)

    def _taken_in_pool(self, program: Program, t: Transcript, pool: str) -> int:
        taken = t.passed_codes | t.in_progress_codes
        return len(taken & set(program.elective_pools.get(pool, ())))

    def _open_elective_slots(self, program: Program, t: Transcript) -> dict[str, int]:
        return {
            pool: max(0, slots - self._taken_in_pool(program, t, pool))
            for pool, slots in program.elective_slot_counts.items()
        }

    def _blockers(self, program: Program, t: Transcript, code: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
        missing = tuple(p for p in self.catalog.course(code).prerequisites if p not in t.passed_codes)
        reasons: list[str] = []
        if missing:
            reasons.append("PREREQ_MISSING")
        if code == program.graduation_project[0]:
            hours = rules.can_register_graduation_project(t.passed_credits, self.cfg)
            if not hours.ok:
                reasons.append(hours.code)
        return missing, tuple(reasons)

    # ------------------------------------------------------------------ queries
    def standing(self, student: StudentRecord) -> Standing:
        t = self.transcript(student)
        cgpa = t.cgpa()
        passed = t.passed_credits
        graduated = passed >= self.cfg.total_hours and (cgpa or 0.0) >= self.cfg.min_graduation_cgpa
        level = rules.academic_level(passed, self.cfg)
        return Standing(
            cgpa=cgpa,
            passed_credits=passed,
            remaining_credits=max(0, self.cfg.total_hours - passed),
            level=level,
            designation=rules.level_designation(level),
            max_credits_regular=rules.max_credit_hours(cgpa, cfg=self.cfg),
            graduated=graduated,
            dismissal=rules.check_dismissal(
                t.major_term_standings(), passed, graduated=graduated, cfg=self.cfg
            ),
        )

    def missing_prerequisites(self, student: StudentRecord, course_code: str) -> tuple[str, ...]:
        self.catalog.course(course_code)
        t = self.transcript(student)
        return tuple(p for p in self.catalog.course(course_code).prerequisites if p not in t.passed_codes)

    def remaining_plan(self, student: StudentRecord) -> RemainingPlan:
        program, t = self._program(student), self.transcript(student)
        taken = t.passed_codes | t.in_progress_codes
        return RemainingPlan(
            remaining_courses=tuple(c for c in program.fixed_course_codes if c not in taken),
            in_progress=tuple(c for c in program.fixed_course_codes if c in t.in_progress_codes),
            open_elective_slots=self._open_elective_slots(program, t),
        )

    def can_start_summer_training(self, student: StudentRecord) -> Decision:
        return rules.can_start_summer_training(self.transcript(student).passed_credits, self.cfg)

    # ------------------------------------------------------------------ suggestion
    def suggest_next_term(
        self, student: StudentRecord, *, summer: bool = False, graduating: bool = False
    ) -> TermSuggestion:
        program, t = self._program(student), self.transcript(student)
        standing = self.standing(student)
        limit = rules.max_credit_hours(standing.cgpa, summer=summer, graduating=graduating, cfg=self.cfg)

        taken = t.passed_codes | t.in_progress_codes
        todo = [c for c in program.fixed_course_codes if c not in taken]
        ordered = [c for c in todo if c in t.failed_codes] + [c for c in todo if c not in t.failed_codes]

        eligible: list[str] = []
        blocked: list[BlockedCourse] = []
        for code in ordered:
            missing, reasons = self._blockers(program, t, code)
            if reasons:
                blocked.append(BlockedCourse(code, missing, reasons))
            else:
                eligible.append(code)

        picked: list[SuggestedCourse] = []
        total = 0
        for code in eligible:
            course = self.catalog.course(code)
            if len(picked) >= self.cfg.max_courses_per_term or total + course.credits > limit:
                continue
            pos = program.plan_position(code)
            reason = "RETAKE" if code in t.failed_codes else f"PLAN_L{pos[0]}S{pos[1]}"  # type: ignore[index]
            picked.append(SuggestedCourse(code, course.name, course.credits, reason))
            total += course.credits

        open_slots = self._open_elective_slots(program, t)
        elective_options: dict[str, tuple[str, ...]] = {}
        for pool, slots in open_slots.items():
            if slots <= 0:
                continue
            options = tuple(
                c
                for c in program.elective_pools.get(pool, ())
                if c not in taken and not self._blockers(program, t, c)[1]
            )
            elective_options[pool] = options

        notes: list[str] = []
        if standing.dismissal.dismissed:
            notes.append("DISMISSAL_REVIEW_REQUIRED")
        elif standing.dismissal.on_probation:
            notes.append("ON_PROBATION")
        if not summer and not graduating and 0 < total < self.cfg.min_regular_credits:
            notes.append("BELOW_MIN_CREDITS")

        return TermSuggestion(
            courses=tuple(picked),
            total_credits=total,
            max_credits=limit,
            elective_options=elective_options,
            open_elective_slots=open_slots,
            blocked=tuple(blocked),
            notes=tuple(notes),
        )

    # ------------------------------------------------------------------ validation
    def validate_registration(
        self,
        student: StudentRecord,
        course_codes: Sequence[str],
        *,
        summer: bool = False,
        graduating: bool = False,
        allow_improvement: bool = False,
    ) -> RegistrationCheck:
        """Check a proposed course list against the regulation. Pure check; nothing is saved."""
        program, t = self._program(student), self.transcript(student)
        standing = self.standing(student)
        limit = rules.max_credit_hours(standing.cgpa, summer=summer, graduating=graduating, cfg=self.cfg)
        v: list[Violation] = []

        if standing.dismissal.dismissed:
            v.append(
                Violation(
                    "DISMISSAL_REVIEW_REQUIRED",
                    "error",
                    detail={
                        "reasons": standing.dismissal.reasons,
                        "last_chance_possible": standing.dismissal.last_chance_possible,
                    },
                )
            )

        seen: set[str] = set()
        total = 0
        improvement_used = t.improvement_hours_used()
        pool_selected: dict[str, int] = {}
        in_any_pool = {c: p for p, codes in program.elective_pools.items() for c in codes}
        fixed = set(program.fixed_course_codes)

        for code in course_codes:
            if code in seen:
                v.append(Violation("DUPLICATE_COURSE", "error", code))
                continue
            seen.add(code)
            course = self.catalog.courses.get(code)
            if course is None:
                v.append(Violation("UNKNOWN_COURSE", "error", code))
                continue
            total += course.credits

            if code in t.passed_codes:
                if not allow_improvement:
                    v.append(Violation("ALREADY_PASSED", "error", code))
                else:
                    improvement_used += course.credits
                    if improvement_used > self.cfg.improvement_hours_cap:
                        v.append(
                            Violation(
                                "IMPROVEMENT_CAP_EXCEEDED",
                                "error",
                                code,
                                {"cap": self.cfg.improvement_hours_cap, "would_use": improvement_used},
                            )
                        )
            elif code in t.in_progress_codes:
                v.append(Violation("ALREADY_IN_PROGRESS", "error", code))

            if code not in t.passed_codes or allow_improvement:
                missing, reasons = self._blockers(program, t, code)
                if "PREREQ_MISSING" in reasons:
                    v.append(Violation("PREREQ_MISSING", "error", code, {"missing": missing}))
                if "GRAD_PROJECT_HOURS" in reasons:
                    d = rules.can_register_graduation_project(t.passed_credits, self.cfg)
                    v.append(Violation("GRAD_PROJECT_HOURS", "error", code, dict(d.detail)))

            if code not in fixed and code not in in_any_pool:
                v.append(Violation("NOT_IN_PROGRAM_PLAN", "warning", code))
            pool = in_any_pool.get(code)
            if pool is not None:
                pool_selected[pool] = pool_selected.get(pool, 0) + 1

        for pool, picked in pool_selected.items():
            slots = program.elective_slot_counts.get(pool, 0)
            have = self._taken_in_pool(program, t, pool)
            if have + picked > slots:
                v.append(Violation("ELECTIVE_POOL_FULL", "warning", detail={"pool": pool, "slots": slots}))

        if total > limit:
            v.append(Violation("CREDITS_EXCEEDED", "error", detail={"total": total, "max": limit}))
        if len(seen) > self.cfg.max_courses_per_term:
            v.append(
                Violation("TOO_MANY_COURSES", "error", detail={"count": len(seen), "max": self.cfg.max_courses_per_term})
            )
        if not summer and not graduating and 0 < total < self.cfg.min_regular_credits:
            v.append(Violation("BELOW_MIN_CREDITS", "warning", detail={"total": total, "min": self.cfg.min_regular_credits}))

        return RegistrationCheck(
            ok=not any(x.severity == "error" for x in v),
            total_credits=total,
            max_credits=limit,
            violations=tuple(v),
        )
