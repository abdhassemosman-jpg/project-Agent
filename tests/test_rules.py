import pytest

from smart_life.academic import rules
from smart_life.academic.domain import Term, TermStanding
from smart_life.academic.regulation import RegulationConfig

CFG = RegulationConfig()


# ---------------------------------------------------------------- grading (guide p.36)
@pytest.mark.parametrize(
    "percent,letter,points",
    [
        (100, "A+", 4.0), (96, "A+", 4.0), (95.99, "A", 3.7), (92, "A", 3.7), (91.99, "A-", 3.4),
        (88, "A-", 3.4), (84, "B+", 3.2), (80, "B", 3.0), (76, "B-", 2.8), (72, "C+", 2.6),
        (68, "C", 2.4), (64, "C-", 2.2), (60, "D+", 2.0), (59.99, "D", 1.5), (55, "D", 1.5),
        (54.99, "D-", 1.0), (50, "D-", 1.0), (49.99, "F", 0.0), (0, "F", 0.0),
    ],
)
def test_grade_bands(percent, letter, points):
    band = rules.grade_from_percent(percent)
    assert (band.letter, band.points) == (letter, points)


def test_pass_needs_30_percent_of_final_exam():
    # final exam is 40 marks: 12/40 = 30% passes, 11/40 fails even with a high total
    assert rules.evaluate_course(70, final_exam_ratio=12 / 40).passed
    failed = rules.evaluate_course(70, final_exam_ratio=11 / 40)
    assert (failed.passed, failed.letter, failed.points) == (False, "F", 0.0)


def test_fail_below_50_percent():
    assert not rules.evaluate_course(49.9, final_exam_ratio=0.9).passed


def test_no_final_exam_rule_when_not_applicable():
    assert rules.evaluate_course(70, final_exam_ratio=None).passed


def test_retake_is_capped_at_83_percent():
    g = rules.evaluate_course(95, is_retake=True)
    assert (g.letter, g.points, g.effective_percent) == ("B", 3.0, 83.0)
    # below the cap the real mark is kept
    assert rules.evaluate_course(70, is_retake=True).points == 2.4


# ---------------------------------------------------------------- GPA (p.37, 44)
def test_gpa_is_credit_weighted():
    # (4.0 * 3 + 2.0 * 2) / 5 = 3.2
    assert rules.compute_gpa([(4.0, 3), (2.0, 2)]) == pytest.approx(3.2)


def test_gpa_none_without_credits():
    assert rules.compute_gpa([]) is None


def test_gpa_exact_boundary_not_hurt_by_float_noise():
    # (2.6*3 + 1.4*3) / 6 is mathematically exactly 2.0 and must compare equal to 2.0
    assert rules.compute_gpa([(2.6, 3), (1.4, 3)]) == 2.0


# ---------------------------------------------------------------- level (p.33)
@pytest.mark.parametrize(
    "passed,level",
    [(0, 100), (29, 100), (30, 200), (62, 200), (63, 300), (97, 300), (98, 400), (138, 400)],
)
def test_academic_level(passed, level):
    assert rules.academic_level(passed) == level


# ---------------------------------------------------------------- credit limits (p.39-40)
@pytest.mark.parametrize(
    "cgpa,expected",
    [(4.0, 21), (3.0, 21), (2.99, 18), (2.0, 18), (1.99, 15), (1.0, 15), (0.99, 12), (0.0, 12), (None, 18)],
)
def test_max_credits_regular(cgpa, expected):
    assert rules.max_credit_hours(cgpa) == expected


def test_max_credits_summer_is_9_for_everyone():
    assert rules.max_credit_hours(3.9, summer=True) == 9
    assert rules.max_credit_hours(1.2, summer=True) == 9


def test_graduating_student_gets_21_only_with_cgpa_2():
    assert rules.max_credit_hours(2.4, graduating=True) == 21
    assert rules.max_credit_hours(1.9, graduating=True) == 15


# ---------------------------------------------------------------- project & training (p.38, 45)
def test_graduation_project_hours_is_97():
    assert CFG.graduation_project_hours == 97  # 70% of 138 = 96.6 -> 97


@pytest.mark.parametrize("passed,ok", [(96, False), (97, True), (138, True)])
def test_graduation_project(passed, ok):
    d = rules.can_register_graduation_project(passed)
    assert d.ok is ok and d.detail["needed"] == 97


def test_summer_training_threshold_is_63_not_65():
    # 47% of 138 = 64.86 -> 65, but finishing level 2 (63 hours) also qualifies
    assert CFG.summer_training_hours == 63
    assert not rules.can_start_summer_training(62).ok
    assert rules.can_start_summer_training(63).ok


# ---------------------------------------------------------------- probation / dismissal (p.45)
def terms(*cgpas):
    return [TermStanding(Term.parse(f"{'Fall' if i % 2 == 0 else 'Spring'} {2020 + (i + 1) // 2}"), c) for i, c in enumerate(cgpas)]


def test_good_standing():
    r = rules.check_dismissal(terms(3.0, 3.1, 3.2), passed_credits=60)
    assert (r.on_probation, r.dismissed, r.reasons) == (False, False, ())


def test_probation_after_one_low_term_but_not_dismissed():
    r = rules.check_dismissal(terms(2.5, 1.8), passed_credits=40)
    assert r.on_probation and not r.dismissed and r.consecutive_probation == 1


def test_four_consecutive_low_terms_dismiss():
    r = rules.check_dismissal(terms(2.5, 1.9, 1.8, 1.7, 1.6), passed_credits=40)
    assert r.dismissed and "CGPA_BELOW_2_CONSECUTIVE" in r.reasons
    assert not r.last_chance_possible


def test_three_consecutive_low_terms_do_not_dismiss():
    assert not rules.check_dismissal(terms(1.9, 1.8, 1.7), passed_credits=40).dismissed


def test_six_scattered_low_terms_dismiss():
    r = rules.check_dismissal(terms(1.9, 2.1, 1.9, 2.1, 1.9, 2.1, 1.9, 2.1, 1.9, 2.1, 1.9), passed_credits=40)
    assert r.total_probation == 6 and r.dismissed and "CGPA_BELOW_2_TOTAL" in r.reasons
    assert r.consecutive_probation == 1  # last term is low, the one before is not


def test_last_chance_possible_with_80_percent_of_hours():
    r = rules.check_dismissal(terms(1.9, 1.8, 1.7, 1.6), passed_credits=111)
    assert r.dismissed and r.last_chance_possible
    r2 = rules.check_dismissal(terms(1.9, 1.8, 1.7, 1.6), passed_credits=110)
    assert r2.dismissed and not r2.last_chance_possible


def test_cgpa_below_one_for_four_terms_has_own_reason_and_no_last_chance():
    r = rules.check_dismissal(terms(0.8, 0.9, 0.7, 0.9), passed_credits=120)
    assert "CGPA_BELOW_1_CONSECUTIVE" in r.reasons and not r.last_chance_possible


def test_max_duration_16_semesters():
    long_history = terms(*([2.5] * 16))
    assert "MAX_DURATION_REACHED" in rules.check_dismissal(long_history, passed_credits=130).reasons
    assert not rules.check_dismissal(long_history, passed_credits=138, graduated=True).dismissed
    assert not rules.check_dismissal(terms(*([2.5] * 15)), passed_credits=130).dismissed
