import pytest

from smart_life.academic.domain import Attempt, Status, Term

from conftest import LEVEL1_SEM1, LEVEL1_SEM2, LEVEL2_SEM1, LEVEL2_SEM2, failed, in_progress, passed, student


def level_done(upto: int, points: float = 3.0):
    """Attempts for levels 1..upto of the common plan, one term per semester."""
    plan = [(LEVEL1_SEM1, "Fall 2022"), (LEVEL1_SEM2, "Spring 2023"), (LEVEL2_SEM1, "Fall 2023"), (LEVEL2_SEM2, "Spring 2024")]
    out = []
    for codes, term in plan[: upto * 2]:
        out += [passed(c, term, points) for c in codes]
    return out


# ---------------------------------------------------------------- standing
def test_new_student_standing(advisor):
    s = advisor.standing(student("AI"))
    assert (s.cgpa, s.passed_credits, s.level, s.max_credits_regular, s.graduated) == (None, 0, 100, 18, False)
    assert s.remaining_credits == 138


def test_standing_after_level_two(advisor):
    s = advisor.standing(student("AI", *level_done(2)))
    assert s.passed_credits == 69  # 18 + 17 + 17 + 17
    assert s.level == 300 and s.designation == "Junior"
    assert s.cgpa == 3.0 and s.max_credits_regular == 21


def test_probation_and_dismissal_come_from_history(advisor):
    # four consecutive terms with CGPA < 2.0 (all grades 1.5)
    attempts = [
        passed("BAS112", "Fall 2022", 1.5),
        passed("BAS113", "Spring 2023", 1.5),
        passed("BAS114", "Fall 2023", 1.5),
        passed("CSC115", "Spring 2024", 1.5),
    ]
    s = advisor.standing(student("AI", *attempts))
    assert s.cgpa == 1.5
    assert s.dismissal.dismissed and s.dismissal.consecutive_probation == 4
    assert s.max_credits_regular == 15


# ---------------------------------------------------------------- prerequisites
def test_missing_prerequisites(advisor):
    assert advisor.missing_prerequisites(student("AI"), "CSC124") == ("CSC115",)
    assert advisor.missing_prerequisites(student("AI", passed("CSC115", "Fall 2024")), "CSC124") == ()
    assert advisor.missing_prerequisites(student("AI"), "BAS112") == ()


def test_failed_or_in_progress_prerequisite_does_not_count(advisor):
    assert advisor.missing_prerequisites(student("AI", failed("CSC115", "Fall 2024")), "CSC124") == ("CSC115",)
    assert advisor.missing_prerequisites(student("AI", in_progress("CSC115", "Fall 2026")), "CSC124") == ("CSC115",)


def test_all_listed_prerequisites_are_required(advisor):
    # CSC311 needs both CSC125 and CSC322
    s = student("AI", passed("CSC125", "Fall 2024"))
    assert advisor.missing_prerequisites(s, "CSC311") == ("CSC322",)


# ---------------------------------------------------------------- suggestion
def test_first_term_suggestion_is_exactly_level1_semester1(advisor):
    sug = advisor.suggest_next_term(student("BIO"))
    assert [c.code for c in sug.courses] == LEVEL1_SEM1
    assert sug.total_credits == 18 and sug.max_credits == 18
    assert all(c.reason == "PLAN_L1S1" for c in sug.courses)


def test_suggestion_respects_prerequisites(advisor):
    sug = advisor.suggest_next_term(student("AI", *[passed(c, "Fall 2022") for c in LEVEL1_SEM1]))
    codes = [c.code for c in sug.courses]
    assert "CSC124" in codes and "BAS123" in codes  # unlocked by CSC115 / BAS113
    assert "CSC222" in codes  # BAS113 only
    assert "AI216" not in codes  # needs AI127
    blocked = {b.code: b for b in sug.blocked}
    assert blocked["AI216"].missing_prerequisites == ("AI127",)


def test_failed_courses_come_first_as_retakes(advisor):
    sug = advisor.suggest_next_term(student("AI", failed("BAS112", "Fall 2022")))
    assert sug.courses[0].code == "BAS112" and sug.courses[0].reason == "RETAKE"


def test_suggestion_never_exceeds_credit_or_course_limits(advisor):
    for program in ("AI", "BIO", "SEC"):
        sug = advisor.suggest_next_term(student(program))
        assert sug.total_credits <= sug.max_credits
        assert len(sug.courses) <= 7


def test_low_cgpa_lowers_the_suggested_load(advisor):
    s = student("AI", passed("BAS112", "Fall 2022", 1.0), passed("BAS113", "Fall 2022", 1.0))
    sug = advisor.suggest_next_term(s)
    assert sug.max_credits == 15 and sug.total_credits <= 15
    assert "ON_PROBATION" in sug.notes


def test_summer_suggestion_is_capped_at_9(advisor):
    sug = advisor.suggest_next_term(student("AI"), summer=True)
    assert sug.max_credits == 9 and sug.total_credits <= 9


def test_graduation_project_is_blocked_below_97_hours(advisor):
    s = student("AI", *level_done(2), passed("AI326", "Fall 2024"), passed("AI314", "Fall 2024"))
    sug = advisor.suggest_next_term(s)
    assert "AI415" not in [c.code for c in sug.courses]


def test_elective_options_are_offered_not_auto_picked(advisor):
    base = level_done(2)
    s = student("AI", *base, passed("CSC322", "Fall 2024"))
    sug = advisor.suggest_next_term(s)
    assert sug.open_elective_slots == {"AI": 3, "GEN": 1}
    assert {"AIE31", "AIE431", "AIE44", "AIE45", "AIE46"} <= set(sug.elective_options["AI"])
    assert "AIE32" not in sug.elective_options["AI"]  # needs AI411
    assert not any(c.code.startswith("AIE") for c in sug.courses)


def test_remaining_plan(advisor):
    s = student("SEC", passed("CSC115", "Fall 2022"), in_progress("BAS112", "Fall 2026"))
    r = advisor.remaining_plan(s)
    assert "CSC115" not in r.remaining_courses and "BAS112" not in r.remaining_courses
    assert r.in_progress == ("BAS112",)
    assert r.open_elective_slots == {"SEC": 3, "GEN": 2}


# ---------------------------------------------------------------- registration validation
def codes(check):
    return [v.code for v in check.violations]


def test_valid_registration(advisor):
    check = advisor.validate_registration(student("AI"), LEVEL1_SEM1)
    assert check.ok and check.total_credits == 18 and check.violations == ()


def test_missing_prerequisite_is_an_error(advisor):
    check = advisor.validate_registration(student("AI"), ["CSC124"])
    assert not check.ok
    (v,) = [x for x in check.violations if x.code == "PREREQ_MISSING"]
    assert v.course == "CSC124" and v.detail["missing"] == ("CSC115",)


def test_credit_limit_depends_on_cgpa(advisor):
    ok_student = student("AI", passed("BAS113", "Fall 2022", 4.0))  # CGPA 4.0 -> 21 allowed
    check = advisor.validate_registration(ok_student, ["BAS112", "BAS114", "BAS116", "CSC125", "AI127", "BAS126", "GEN001"])
    assert check.max_credits == 21 and check.total_credits == 20 and check.ok
    low = student("AI", passed("BAS113", "Fall 2022", 1.0))  # CGPA 1.0 -> 15 allowed
    check = advisor.validate_registration(low, ["BAS112", "BAS114", "BAS116", "CSC125", "AI127", "BAS126"])
    assert not check.ok and "CREDITS_EXCEEDED" in codes(check)


def test_more_than_seven_courses_is_an_error(advisor):
    check = advisor.validate_registration(
        student("AI", passed("BAS113", "Fall 2022", 4.0)),
        ["GEN002", "GEN001", "CSC115", "BAS112", "BAS114", "BAS116", "CSC125", "AI127"],
    )
    assert "TOO_MANY_COURSES" in codes(check)


def test_already_passed_and_in_progress(advisor):
    s = student("AI", passed("BAS112", "Fall 2022"), in_progress("BAS113", "Fall 2026"))
    check = advisor.validate_registration(s, ["BAS112", "BAS113"])
    assert codes(check).count("ALREADY_PASSED") == 1 and "ALREADY_IN_PROGRESS" in codes(check)


def test_improvement_retake_allowed_up_to_9_hours(advisor):
    s = student("AI", passed("BAS112", "Fall 2022", 2.0), passed("BAS113", "Fall 2022", 2.0), passed("BAS114", "Fall 2022", 2.0), passed("BAS116", "Fall 2022", 2.0))
    ok = advisor.validate_registration(s, ["BAS112", "BAS113", "BAS114"], allow_improvement=True)
    assert ok.ok
    over = advisor.validate_registration(s, ["BAS112", "BAS113", "BAS114", "BAS116"], allow_improvement=True)
    assert "IMPROVEMENT_CAP_EXCEEDED" in codes(over)


def test_duplicate_and_unknown_courses(advisor):
    check = advisor.validate_registration(student("AI"), ["BAS112", "BAS112", "NOPE999"])
    assert "DUPLICATE_COURSE" in codes(check) and "UNKNOWN_COURSE" in codes(check)


def test_course_outside_program_is_only_a_warning(advisor):
    check = advisor.validate_registration(student("AI"), ["BIO315", "BAS112", "BAS113", "BAS114", "GEN001"])
    assert check.ok
    assert any(v.code == "NOT_IN_PROGRAM_PLAN" and v.course == "BIO315" for v in check.violations)


def test_graduation_project_needs_97_hours_and_prerequisite(advisor):
    s = student("AI", *level_done(2))
    check = advisor.validate_registration(s, ["AI415"])
    assert not check.ok
    assert {"GRAD_PROJECT_HOURS"} <= set(codes(check))


def test_below_min_credits_is_a_warning_unless_graduating(advisor):
    check = advisor.validate_registration(student("AI"), ["BAS112", "BAS113"])
    assert check.ok and "BELOW_MIN_CREDITS" in codes(check)
    check = advisor.validate_registration(student("AI"), ["BAS112", "BAS113"], graduating=True)
    assert "BELOW_MIN_CREDITS" not in codes(check)


def test_dismissed_student_cannot_register(advisor):
    attempts = [
        passed("BAS112", "Fall 2022", 1.5),
        passed("BAS113", "Spring 2023", 1.5),
        passed("BAS114", "Fall 2023", 1.5),
        passed("CSC115", "Spring 2024", 1.5),
    ]
    check = advisor.validate_registration(student("AI", *attempts), ["GEN002"])
    assert not check.ok and "DISMISSAL_REVIEW_REQUIRED" in codes(check)


def test_summer_training_eligibility(advisor):
    assert not advisor.can_start_summer_training(student("AI")).ok
    assert advisor.can_start_summer_training(student("AI", *level_done(2))).ok


def test_graduated_student(advisor, catalog):
    program = catalog.program("SEC")
    attempts = [passed(c, "Fall 2024", 3.7) for c in program.fixed_course_codes]
    attempts += [passed(c, "Spring 2025", 3.7) for c in program.elective_pools["SEC"][:3]]
    attempts += [passed("GENEL1", "Spring 2025", 3.7), passed("GENEL2", "Spring 2025", 3.7)]
    s = advisor.standing(student("SEC", *attempts))
    assert s.passed_credits == 138 and s.graduated
    assert advisor.remaining_plan(student("SEC", *attempts)).open_elective_slots == {"SEC": 0, "GEN": 0}
