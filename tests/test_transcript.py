import pytest

from smart_life.academic.catalog import UnknownCourseError
from smart_life.academic.domain import Attempt, Season, Status, Term
from smart_life.academic.transcript import Transcript

from conftest import failed, in_progress, passed


def T(*attempts):  # noqa: N802
    return attempts


def test_term_ordering_and_parse():
    assert Term.parse("Spring 2026") < Term.parse("Summer 2026") < Term.parse("Fall 2026") < Term.parse("Spring 2027")
    assert Term.parse(" fall 2026 ") == Term(2026, Season.FALL)
    with pytest.raises(ValueError):
        Term.parse("Winter 2026")


def test_attempt_validation():
    with pytest.raises(ValueError):
        Attempt("BAS112", Term.parse("Fall 2026"), Status.PASSED)  # no points
    with pytest.raises(ValueError):
        Attempt("BAS112", Term.parse("Fall 2026"), Status.PASSED, 0.0)  # passed with F points
    with pytest.raises(ValueError):
        Attempt("BAS112", Term.parse("Fall 2026"), Status.FAILED, 1.0)


def test_cgpa_is_credit_weighted(catalog):
    # BAS112 (3 cr) A+ = 4.0, GEN002 (2 cr) D = 1.5 -> (12 + 3) / 5 = 3.0
    t = Transcript([passed("BAS112", "Fall 2024", 4.0), passed("GEN002", "Fall 2024", 1.5)], catalog)
    assert t.cgpa() == 3.0
    assert t.passed_credits == 5


def test_only_last_grade_counts_after_retake(catalog):
    t = Transcript(
        [failed("BAS112", "Fall 2024"), passed("BAS112", "Spring 2025", 3.0), passed("GEN002", "Fall 2024", 3.0)],
        catalog,
    )
    # F is replaced by the retake grade: (3.0*3 + 3.0*2) / 5
    assert t.cgpa() == 3.0
    assert t.cgpa(upto=Term.parse("Fall 2024")) == pytest.approx((0.0 * 3 + 3.0 * 2) / 5)
    assert t.failed_codes == frozenset()


def test_failed_course_is_listed_for_retake(catalog):
    t = Transcript([failed("BAS112", "Fall 2024")], catalog)
    assert t.failed_codes == {"BAS112"}
    assert t.passed_credits == 0


def test_withdrawn_incomplete_audit_and_in_progress_do_not_touch_gpa(catalog):
    t = Transcript(
        [
            passed("BAS112", "Fall 2024", 4.0),
            Attempt("BAS113", Term.parse("Fall 2024"), Status.WITHDRAWN),
            Attempt("BAS114", Term.parse("Fall 2024"), Status.INCOMPLETE),
            Attempt("GEN001", Term.parse("Fall 2024"), Status.AUDIT),
            in_progress("CSC115", "Spring 2025"),
        ],
        catalog,
    )
    assert t.cgpa() == 4.0
    assert t.passed_credits == 3
    assert t.in_progress_codes == {"CSC115"}


def test_no_graded_courses_means_no_cgpa(catalog):
    assert Transcript([in_progress("BAS112", "Fall 2026")], catalog).cgpa() is None


def test_sgpa_uses_only_that_term(catalog):
    t = Transcript([passed("BAS112", "Fall 2024", 4.0), passed("BAS113", "Spring 2025", 2.0)], catalog)
    assert t.sgpa(Term.parse("Fall 2024")) == 4.0
    assert t.sgpa(Term.parse("Spring 2025")) == 2.0
    assert t.cgpa() == 3.0


def test_major_term_standings_skip_summer(catalog):
    t = Transcript(
        [passed("BAS112", "Fall 2024", 4.0), passed("BAS113", "Summer 2025", 2.0), passed("BAS114", "Fall 2025", 2.0)],
        catalog,
    )
    standings = t.major_term_standings()
    assert [s.term for s in standings] == [Term.parse("Fall 2024"), Term.parse("Fall 2025")]
    assert standings[1].cgpa == pytest.approx((4 * 3 + 2 * 3 + 2 * 3) / 9)  # summer course still counts in CGPA


def test_improvement_hours_counts_retake_of_passed_course_once(catalog):
    t = Transcript(
        [passed("BAS112", "Fall 2024", 2.0), passed("BAS112", "Spring 2025", 3.0), passed("BAS112", "Fall 2025", 3.0)],
        catalog,
    )
    assert t.improvement_hours_used() == 3
    assert Transcript([failed("BAS112", "Fall 2024"), passed("BAS112", "Spring 2025", 2.0)], catalog).improvement_hours_used() == 0


def test_unknown_course_is_rejected(catalog):
    with pytest.raises(UnknownCourseError):
        Transcript([passed("NOPE999", "Fall 2024")], catalog)


def test_same_course_twice_in_one_term_is_rejected(catalog):
    with pytest.raises(ValueError):
        Transcript([passed("BAS112", "Fall 2024"), failed("BAS112", "Fall 2024")], catalog)
