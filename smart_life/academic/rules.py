"""Pure regulation rules: numbers in, decision out. No database, no I/O, no LLM.

These functions are what the AI Agent should call as tools; the LLM only explains the result.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

from .domain import Decision, TermStanding
from .regulation import DEFAULT_CONFIG, GRADE_BANDS, LEVEL_DESIGNATIONS, GradeBand, RegulationConfig, ceil_exact


# --------------------------------------------------------------------------- grading (p.36, 43)

def grade_from_percent(percent: float) -> GradeBand:
    for band in GRADE_BANDS:
        if percent >= band.min_percent:
            return band
    return GRADE_BANDS[-1]


@dataclass(frozen=True)
class CourseGrade:
    letter: str
    points: float
    passed: bool
    effective_percent: float


def evaluate_course(
    total_percent: float,
    *,
    final_exam_ratio: Optional[float] = None,
    is_retake: bool = False,
    cfg: RegulationConfig = DEFAULT_CONFIG,
) -> CourseGrade:
    """Grade one course attempt.

    ``final_exam_ratio`` is the final written exam mark divided by its maximum (0-1). Pass
    ``None`` for courses without a standard written final (e.g. graduation project): the 30%
    sub-rule is then skipped. A retake is graded on its real mark but capped at 83% (B).
    """
    effective = min(total_percent, cfg.retake_cap_percent) if is_retake else total_percent
    failed_final = final_exam_ratio is not None and final_exam_ratio < cfg.min_final_exam_ratio
    if effective < cfg.passing_percent or failed_final:
        return CourseGrade("F", 0.0, False, effective)
    band = grade_from_percent(effective)
    return CourseGrade(band.letter, band.points, True, effective)


def compute_gpa(entries: Iterable[tuple[float, int]]) -> Optional[float]:
    """Credit-weighted GPA of (points, credit_hours) pairs; ``None`` when there are no credits.

    Points are multiples of 0.1, so the sum is done in integers to avoid float drift
    (e.g. a CGPA that is exactly 2.00 must compare equal to 2.0).
    """
    weighted = 0
    credits = 0
    for points, hours in entries:
        weighted += round(points * 10) * hours
        credits += hours
    return None if credits == 0 else weighted / (10 * credits)


# --------------------------------------------------------------------------- level (p.33)

def academic_level(passed_credits: int, cfg: RegulationConfig = DEFAULT_CONFIG) -> int:
    level = cfg.level_entry_hours[0][1]
    for min_hours, lvl in cfg.level_entry_hours:
        if passed_credits >= min_hours:
            level = lvl
    return level


def level_designation(level: int) -> str:
    return LEVEL_DESIGNATIONS[level]


# --------------------------------------------------------------------------- registration (p.39-40)

def max_credit_hours(
    cgpa: Optional[float],
    *,
    summer: bool = False,
    graduating: bool = False,
    cfg: RegulationConfig = DEFAULT_CONFIG,
) -> int:
    """Maximum credit hours a student may register in one term.

    ``cgpa=None`` (first semester, no GPA yet) gets the regular limit. A graduating student with
    CGPA >= 2.00 may take up to 21 hours (p.39).
    """
    if summer:
        return cfg.summer_max_credits
    if cgpa is None:
        return cfg.new_student_max_credits
    base = cfg.credit_limit_floor
    for min_cgpa, limit in cfg.credit_limit_tiers:
        if cgpa >= min_cgpa:
            base = limit
            break
    if graduating and cgpa >= cfg.min_graduation_cgpa:
        return max(base, cfg.graduating_max_credits)
    return base


# --------------------------------------------------------------------------- eligibility (p.38, 45)

def can_register_graduation_project(passed_credits: int, cfg: RegulationConfig = DEFAULT_CONFIG) -> Decision:
    needed = cfg.graduation_project_hours
    return Decision(
        passed_credits >= needed,
        "GRAD_PROJECT_HOURS",
        {"needed": needed, "have": passed_credits},
    )


def can_start_summer_training(passed_credits: int, cfg: RegulationConfig = DEFAULT_CONFIG) -> Decision:
    needed = cfg.summer_training_hours
    return Decision(
        passed_credits >= needed,
        "SUMMER_TRAINING_HOURS",
        {"needed": needed, "have": passed_credits},
    )


# --------------------------------------------------------------------------- probation / dismissal (p.45)

def _trailing_run(flags: Sequence[bool]) -> int:
    run = 0
    for flag in reversed(flags):
        if not flag:
            break
        run += 1
    return run


@dataclass(frozen=True)
class DismissalCheck:
    on_probation: bool
    dismissed: bool
    reasons: tuple[str, ...]
    consecutive_probation: int
    total_probation: int
    last_chance_possible: bool  # dismissal by GPA, but >= 80% of hours passed: the college council may grant 2 more semesters


def check_dismissal(
    major_terms: Sequence[TermStanding],
    passed_credits: int,
    *,
    graduated: bool = False,
    cfg: RegulationConfig = DEFAULT_CONFIG,
) -> DismissalCheck:
    """Evaluate probation and dismissal from the CGPA after each completed *major* term.

    ``major_terms`` must be in chronological order (summer terms excluded).
    """
    below_probation = [t.cgpa < cfg.probation_cgpa for t in major_terms]
    below_severe = [t.cgpa < cfg.severe_cgpa for t in major_terms]

    consecutive = _trailing_run(below_probation)
    total = sum(below_probation)

    reasons: list[str] = []
    if consecutive >= cfg.consecutive_probation_limit:
        reasons.append("CGPA_BELOW_2_CONSECUTIVE")
    if total >= cfg.total_probation_limit:
        reasons.append("CGPA_BELOW_2_TOTAL")
    if _trailing_run(below_severe) >= cfg.severe_consecutive_limit:
        reasons.append("CGPA_BELOW_1_CONSECUTIVE")
    if not graduated and len(major_terms) >= cfg.max_regular_semesters:
        reasons.append("MAX_DURATION_REACHED")

    gpa_reasons = {"CGPA_BELOW_2_CONSECUTIVE", "CGPA_BELOW_2_TOTAL"}
    last_chance = (
        bool(reasons)
        and set(reasons) <= gpa_reasons
        and passed_credits >= cfg.last_chance_hours
    )
    return DismissalCheck(
        on_probation=bool(below_probation) and below_probation[-1],
        dismissed=bool(reasons),
        reasons=tuple(reasons),
        consecutive_probation=consecutive,
        total_probation=total,
        last_chance_possible=last_chance,
    )
