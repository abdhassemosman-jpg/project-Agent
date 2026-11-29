"""Everything derived from a student's attempts: passed hours, GPA, per-term standing.

Nothing here is stored. CGPA, passed credits and probation counters are always recomputed from the
attempts, so they can never disagree with the academic record.
"""

from __future__ import annotations

from typing import Iterable, Optional

from .catalog import Catalog
from .domain import Attempt, Status, Term, TermStanding
from .rules import compute_gpa


class Transcript:
    def __init__(self, attempts: Iterable[Attempt], catalog: Catalog):
        self._catalog = catalog
        self._attempts = tuple(sorted(attempts, key=lambda a: a.term))
        seen: set[tuple[str, Term]] = set()
        for a in self._attempts:
            catalog.course(a.course_code)  # raises UnknownCourseError
            key = (a.course_code, a.term)
            if key in seen:
                raise ValueError(f"{a.course_code} is registered twice in {a.term}")
            seen.add(key)

    # ------------------------------------------------------------------ sets of courses
    @property
    def passed_codes(self) -> frozenset[str]:
        return frozenset(a.course_code for a in self._attempts if a.status is Status.PASSED)

    @property
    def in_progress_codes(self) -> frozenset[str]:
        return frozenset(a.course_code for a in self._attempts if a.status is Status.IN_PROGRESS)

    @property
    def failed_codes(self) -> frozenset[str]:
        """Courses that were failed and not passed since: they need a retake."""
        return frozenset(
            code
            for code, last in self._latest_graded().items()
            if last.status is Status.FAILED and code not in self.passed_codes
        )

    @property
    def passed_credits(self) -> int:
        """Hours earned. A course counts once, even if retaken to improve the grade."""
        return sum(self._catalog.course(c).credits for c in self.passed_codes)

    # ------------------------------------------------------------------ GPA
    def _latest_graded(self, upto: Optional[Term] = None) -> dict[str, Attempt]:
        """Last graded attempt per course (the guide counts only the last grade, p.37/44)."""
        latest: dict[str, Attempt] = {}
        for a in self._attempts:  # chronological
            if a.status.is_graded and (upto is None or a.term <= upto):
                latest[a.course_code] = a
        return latest

    def cgpa(self, upto: Optional[Term] = None) -> Optional[float]:
        return compute_gpa(
            (a.points, self._catalog.course(code).credits)  # type: ignore[misc]
            for code, a in self._latest_graded(upto).items()
        )

    def sgpa(self, term: Term) -> Optional[float]:
        return compute_gpa(
            (a.points, self._catalog.course(a.course_code).credits)  # type: ignore[misc]
            for a in self._attempts
            if a.term == term and a.status.is_graded
        )

    def major_term_standings(self) -> list[TermStanding]:
        """CGPA after each completed fall/spring term that has at least one graded course."""
        terms = sorted({a.term for a in self._attempts if a.term.is_major and a.status.is_graded})
        standings = []
        for t in terms:
            cgpa = self.cgpa(t)
            if cgpa is not None:
                standings.append(TermStanding(t, cgpa))
        return standings

    # ------------------------------------------------------------------ improvement retakes (p.44)
    def improvement_hours_used(self) -> int:
        """Credit hours of courses that were retaken after already being passed."""
        total = 0
        passed_so_far: set[str] = set()
        counted: set[str] = set()
        for a in self._attempts:
            if a.course_code in passed_so_far and a.course_code not in counted and a.status is not Status.WITHDRAWN:
                total += self._catalog.course(a.course_code).credits
                counted.add(a.course_code)
            if a.status is Status.PASSED:
                passed_so_far.add(a.course_code)
        return total
