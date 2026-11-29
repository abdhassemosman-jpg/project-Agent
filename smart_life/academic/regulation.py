"""Regulation constants for the Faculty of Computers and AI, Sphinx University.

Every number here comes from the Student Guide (page references in comments).
Nothing in this module touches a database: change the regulation here (or build a
different ``RegulationConfig``) and the rules in ``rules.py`` follow.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


def ceil_exact(x: float) -> int:
    """ceil() that is not fooled by float noise (96.60000000001 -> 97, 97.0000001 -> 97)."""
    return math.ceil(round(x, 9))


@dataclass(frozen=True)
class GradeBand:
    min_percent: float
    letter: str
    points: float


# p.36 - percentage -> letter -> points
GRADE_BANDS: tuple[GradeBand, ...] = (
    GradeBand(96, "A+", 4.0),
    GradeBand(92, "A", 3.7),
    GradeBand(88, "A-", 3.4),
    GradeBand(84, "B+", 3.2),
    GradeBand(80, "B", 3.0),
    GradeBand(76, "B-", 2.8),
    GradeBand(72, "C+", 2.6),
    GradeBand(68, "C", 2.4),
    GradeBand(64, "C-", 2.2),
    GradeBand(60, "D+", 2.0),
    GradeBand(55, "D", 1.5),
    GradeBand(50, "D-", 1.0),
    GradeBand(0, "F", 0.0),
)

LEVEL_DESIGNATIONS = {100: "Freshman", 200: "Sophomore", 300: "Junior", 400: "Senior"}


@dataclass(frozen=True)
class RegulationConfig:
    total_hours: int = 138  # p.30

    # p.33 - (minimum passed hours, level). Level 200 starts after 30 passed hours, etc.
    level_entry_hours: tuple[tuple[int, int], ...] = ((0, 100), (30, 200), (63, 300), (98, 400))

    # p.43 - passing: total >= 50% AND final written exam >= 30% of its marks
    passing_percent: float = 50.0
    min_final_exam_ratio: float = 0.30
    # p.41/44 - a retaken course is graded on the real mark but capped at 83% (top of B)
    retake_cap_percent: float = 83.0
    # p.44 - at most 9 credit hours may be retaken to improve a passed course
    improvement_hours_cap: int = 9

    # p.39-40 - registration limits: (minimum CGPA, max credit hours), checked top-down
    credit_limit_tiers: tuple[tuple[float, int], ...] = ((3.0, 21), (2.0, 18), (1.0, 15))
    credit_limit_floor: int = 12  # CGPA < 1.0
    new_student_max_credits: int = 18  # no CGPA yet (first semester plan is 18 hours)
    graduating_max_credits: int = 21
    summer_max_credits: int = 9
    min_regular_credits: int = 9
    max_courses_per_term: int = 7

    # p.37 - a student graduates only with CGPA >= 2.00
    min_graduation_cgpa: float = 2.0

    # p.38 - graduation project needs 70% of the required hours
    graduation_project_ratio: float = 0.70
    # p.45 - summer training: 47% of required hours OR level 2 completed
    summer_training_ratio: float = 0.47

    # p.45 - probation / dismissal
    probation_cgpa: float = 2.0
    consecutive_probation_limit: int = 4
    total_probation_limit: int = 6
    severe_cgpa: float = 1.0
    severe_consecutive_limit: int = 4
    max_regular_semesters: int = 16  # 8 years, suspended semesters excluded
    last_chance_hours_ratio: float = 0.80

    @property
    def graduation_project_hours(self) -> int:
        return ceil_exact(self.total_hours * self.graduation_project_ratio)

    @property
    def level_two_completed_hours(self) -> int:
        """Passed hours at which the student moves from level 200 to level 300."""
        return next(h for h, lvl in self.level_entry_hours if lvl == 300)

    @property
    def summer_training_hours(self) -> int:
        # The guide says "47% OR finishing level 2". 47% of 138 is 64.86 -> 65, but level 2
        # is finished at 63, so the effective threshold is the smaller of the two.
        return min(ceil_exact(self.total_hours * self.summer_training_ratio), self.level_two_completed_hours)

    @property
    def last_chance_hours(self) -> int:
        return ceil_exact(self.total_hours * self.last_chance_hours_ratio)


DEFAULT_CONFIG = RegulationConfig()
