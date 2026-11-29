"""Plain data types shared by every layer (no database, no framework)."""

from __future__ import annotations

import enum
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional


class Season(enum.IntEnum):
    # Values give chronological order inside one calendar year: Spring < Summer < Fall.
    SPRING = 1
    SUMMER = 2
    FALL = 3

    @property
    def is_major(self) -> bool:
        return self is not Season.SUMMER


@dataclass(frozen=True, order=True)
class Term:
    year: int  # calendar year, e.g. Fall 2026 -> 2026
    season: Season

    _PATTERN = re.compile(r"^\s*(fall|spring|summer)\s+(\d{4})\s*$", re.IGNORECASE)

    @classmethod
    def parse(cls, text: str) -> "Term":
        m = cls._PATTERN.match(text)
        if not m:
            raise ValueError(f"Bad term {text!r}; expected e.g. 'Fall 2026'")
        return cls(int(m.group(2)), Season[m.group(1).upper()])

    @property
    def is_major(self) -> bool:
        return self.season.is_major

    def __str__(self) -> str:
        return f"{self.season.name.title()} {self.year}"


class Status(str, enum.Enum):
    PASSED = "passed"
    FAILED = "failed"
    IN_PROGRESS = "in_progress"
    WITHDRAWN = "withdrawn"  # W / FW: ignored by GPA (p.37)
    INCOMPLETE = "incomplete"  # I: ignored by GPA
    AUDIT = "audit"  # AU: ignored by GPA

    @property
    def is_graded(self) -> bool:
        return self in (Status.PASSED, Status.FAILED)


@dataclass(frozen=True)
class Attempt:
    """One enrollment of a student in a course during one term."""

    course_code: str
    term: Term
    status: Status
    points: Optional[float] = None  # 0.0-4.0; required for PASSED / FAILED

    def __post_init__(self) -> None:
        if self.status.is_graded:
            if self.points is None:
                raise ValueError(f"{self.course_code}: a {self.status.value} attempt needs grade points")
            if not 0.0 <= self.points <= 4.0:
                raise ValueError(f"{self.course_code}: points {self.points} outside 0.0-4.0")
            if self.status is Status.PASSED and self.points < 1.0:
                raise ValueError(f"{self.course_code}: a passed attempt needs >= 1.0 points (D-)")
            if self.status is Status.FAILED and self.points != 0.0:
                raise ValueError(f"{self.course_code}: a failed attempt must have 0.0 points")


@dataclass(frozen=True)
class StudentRecord:
    student_id: int
    program_code: str
    attempts: tuple[Attempt, ...] = ()


@dataclass(frozen=True)
class TermStanding:
    term: Term
    cgpa: float  # cumulative GPA after this term


@dataclass(frozen=True)
class Decision:
    """Result of a yes/no rule. ``code`` is a stable machine-readable reason; the UI translates it."""

    ok: bool
    code: str
    detail: Mapping[str, Any] = field(default_factory=dict)
