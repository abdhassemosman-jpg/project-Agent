import pytest

from smart_life.academic import catalog_data as data
from smart_life.academic.catalog import Catalog, CatalogError, Course, Program, build_sphinx_catalog


@pytest.mark.parametrize("program", ["AI", "BIO", "SEC"])
def test_every_program_is_138_hours(catalog, program):
    assert sum(t.credits for t in catalog.program(program).terms) == 138


@pytest.mark.parametrize("program", ["AI", "BIO", "SEC"])
def test_semester_totals_match_the_printed_guide(catalog, program):
    got = {(t.level, t.semester): t.credits for t in catalog.program(program).terms}
    assert got == data.PRINTED_TERM_TOTALS[program]


@pytest.mark.parametrize("program", ["AI", "BIO", "SEC"])
def test_each_program_has_three_program_electives(catalog, program):
    assert catalog.program(program).elective_slot_counts[program] == 3


def test_levels_one_and_two_are_common(catalog):
    common = {(t.level, t.semester): t.slots for t in catalog.program("AI").terms if t.level <= 2}
    for code in ("BIO", "SEC"):
        other = {(t.level, t.semester): t.slots for t in catalog.program(code).terms if t.level <= 2}
        assert other == common


def test_known_prerequisite_gaps_in_the_guide(catalog):
    """The guide itself contains prerequisites outside the AI program; the data must flag them."""
    assert catalog.prerequisite_gaps("AI") == [("AI414", "CSC312"), ("SEC422", "SEC411")]
    assert catalog.prerequisite_gaps("BIO") == []
    assert catalog.prerequisite_gaps("SEC") == []


def test_graduation_projects_chain(catalog):
    for code, (first, second) in data.GRADUATION_PROJECTS.items():
        assert catalog.course(first).prerequisites == ("CSC227",)
        assert catalog.course(second).prerequisites == (first,)


def test_cycle_is_rejected():
    courses = [Course("A1", "a", 3, ("B1",)), Course("B1", "b", 3, ("A1",))]
    with pytest.raises(CatalogError, match="cycle"):
        Catalog(courses, [])


def test_self_prerequisite_is_rejected():
    with pytest.raises(CatalogError, match="own prerequisite"):
        Catalog([Course("A1", "a", 3, ("A1",))], [])


def test_unknown_prerequisite_is_rejected():
    with pytest.raises(CatalogError, match="unknown prerequisite"):
        Catalog([Course("A1", "a", 3, ("ZZZ",))], [])


def test_wrong_total_is_rejected(catalog):
    p = catalog.program("AI")
    short = Program(p.code, p.name, 138, p.terms[:-1], p.elective_pools, p.graduation_project)
    with pytest.raises(CatalogError):
        Catalog(catalog.courses.values(), [short])


def test_build_is_repeatable():
    assert build_sphinx_catalog().program("SEC").fixed_course_codes == build_sphinx_catalog().program("SEC").fixed_course_codes
