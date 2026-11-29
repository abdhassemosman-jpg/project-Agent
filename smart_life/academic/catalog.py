"""Validated, immutable course catalog and program plans."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from . import catalog_data as data


class CatalogError(ValueError):
    """The catalog data is inconsistent."""


class UnknownCourseError(CatalogError):
    pass


@dataclass(frozen=True)
class Course:
    code: str
    name: str
    credits: int
    prerequisites: tuple[str, ...] = ()


@dataclass(frozen=True)
class Slot:
    """One line of a semester plan: a fixed course, or an elective placeholder for a pool."""

    credits: int
    course_code: str | None = None
    pool: str | None = None
    label: str = ""

    @property
    def is_elective(self) -> bool:
        return self.course_code is None


@dataclass(frozen=True)
class PlanTerm:
    level: int
    semester: int
    slots: tuple[Slot, ...]

    @property
    def credits(self) -> int:
        return sum(s.credits for s in self.slots)


@dataclass(frozen=True)
class Program:
    code: str
    name: str
    total_hours: int
    terms: tuple[PlanTerm, ...]
    elective_pools: Mapping[str, tuple[str, ...]]
    graduation_project: tuple[str, str]

    @property
    def fixed_course_codes(self) -> tuple[str, ...]:
        """Fixed plan courses in plan order."""
        return tuple(s.course_code for t in self.terms for s in t.slots if s.course_code)

    @property
    def elective_slot_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for t in self.terms:
            for s in t.slots:
                if s.is_elective:
                    counts[s.pool] = counts.get(s.pool, 0) + 1  # type: ignore[index]
        return counts

    def plan_position(self, code: str) -> tuple[int, int] | None:
        for t in self.terms:
            if any(s.course_code == code for s in t.slots):
                return (t.level, t.semester)
        return None


class Catalog:
    def __init__(self, courses: Iterable[Course], programs: Iterable[Program]):
        self._courses: dict[str, Course] = {}
        for c in courses:
            if c.code in self._courses:
                raise CatalogError(f"duplicate course {c.code}")
            self._courses[c.code] = c
        self._programs = {p.code: p for p in programs}
        self._validate()

    # ------------------------------------------------------------------ lookups
    @property
    def courses(self) -> Mapping[str, Course]:
        return self._courses

    @property
    def programs(self) -> Mapping[str, Program]:
        return self._programs

    def course(self, code: str) -> Course:
        try:
            return self._courses[code]
        except KeyError:
            raise UnknownCourseError(f"unknown course {code!r}") from None

    def program(self, code: str) -> Program:
        try:
            return self._programs[code]
        except KeyError:
            raise CatalogError(f"unknown program {code!r}") from None

    # ------------------------------------------------------------------ analysis
    def prerequisite_gaps(self, program_code: str) -> list[tuple[str, str]]:
        """(course, prerequisite) pairs where the prerequisite is not part of the program at all.

        A student in this program can never satisfy such a pair using the printed plan/electives.
        """
        p = self.program(program_code)
        reachable = set(p.fixed_course_codes)
        for pool in p.elective_pools.values():
            reachable.update(pool)
        gaps = []
        for code in sorted(reachable):
            for pre in self.course(code).prerequisites:
                if pre not in reachable:
                    gaps.append((code, pre))
        return gaps

    # ------------------------------------------------------------------ validation
    def _validate(self) -> None:
        for c in self._courses.values():
            for pre in c.prerequisites:
                if pre == c.code:
                    raise CatalogError(f"{c.code} is its own prerequisite")
                if pre not in self._courses:
                    raise CatalogError(f"{c.code} has unknown prerequisite {pre}")
        self._check_acyclic()
        for p in self._programs.values():
            self._validate_program(p)

    def _check_acyclic(self) -> None:
        state: dict[str, int] = {}  # 1 = visiting, 2 = done

        def visit(code: str, path: list[str]) -> None:
            if state.get(code) == 2:
                return
            if state.get(code) == 1:
                raise CatalogError("prerequisite cycle: " + " -> ".join(path + [code]))
            state[code] = 1
            for pre in self._courses[code].prerequisites:
                visit(pre, path + [code])
            state[code] = 2

        for code in self._courses:
            visit(code, [])

    def _validate_program(self, p: Program) -> None:
        fixed = p.fixed_course_codes
        if len(set(fixed)) != len(fixed):
            raise CatalogError(f"{p.code}: a course appears twice in the plan")
        for code in fixed:
            if code not in self._courses:
                raise CatalogError(f"{p.code}: plan course {code} is not in the catalog")
        for t in p.terms:
            for s in t.slots:
                if s.course_code and self._courses[s.course_code].credits != s.credits:
                    raise CatalogError(f"{p.code}: credit mismatch for {s.course_code}")
        total = sum(t.credits for t in p.terms)
        if total != p.total_hours:
            raise CatalogError(f"{p.code}: plan sums to {total} hours, expected {p.total_hours}")
        for pool_name, codes in p.elective_pools.items():
            for code in codes:
                if code not in self._courses:
                    raise CatalogError(f"{p.code}: elective {code} is not in the catalog")
                if code in fixed:
                    raise CatalogError(f"{p.code}: elective {code} is also a fixed plan course")
        for pool in p.elective_slot_counts:
            if pool not in p.elective_pools:
                raise CatalogError(f"{p.code}: elective slot uses unknown pool {pool}")
        for project in p.graduation_project:
            if project not in fixed:
                raise CatalogError(f"{p.code}: graduation project {project} is not in the plan")


def _to_slot(raw: data.Slot) -> Slot:
    if isinstance(raw, str):
        return Slot(credits=-1, course_code=raw)  # credits patched in by build()
    pool, label, credits = raw
    return Slot(credits=credits, pool=pool, label=label)


def build_sphinx_catalog() -> Catalog:
    """Build the validated catalog for the Faculty of Computers and AI (138 hours, 3 programs)."""
    courses = [Course(code, name, credits, tuple(pre)) for code, name, credits, pre in data.COURSES]
    credit_of = {c.code: c.credits for c in courses}

    programs = []
    for code, specific in data.PROGRAM_PLANS.items():
        plan = {**data.COMMON_PLAN, **specific}
        terms = []
        for (level, semester) in sorted(plan):
            slots = []
            for raw in plan[(level, semester)]:
                s = _to_slot(raw)
                if s.course_code:
                    if s.course_code not in credit_of:
                        raise CatalogError(f"{code}: plan course {s.course_code} is not in the catalog")
                    s = Slot(credits=credit_of[s.course_code], course_code=s.course_code)
                slots.append(s)
            terms.append(PlanTerm(level, semester, tuple(slots)))
        programs.append(
            Program(
                code=code,
                name=data.PROGRAM_NAMES[code],
                total_hours=138,
                terms=tuple(terms),
                elective_pools=data.ELECTIVE_POOLS[code],
                graduation_project=data.GRADUATION_PROJECTS[code],
            )
        )
    return Catalog(courses, programs)
