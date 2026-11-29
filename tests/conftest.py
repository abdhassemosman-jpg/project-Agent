import pytest

from smart_life.academic import AdvisorService, Attempt, Status, StudentRecord, Term, build_sphinx_catalog


@pytest.fixture(scope="session")
def catalog():
    return build_sphinx_catalog()


@pytest.fixture(scope="session")
def advisor(catalog):
    return AdvisorService(catalog)


def passed(code: str, term: str, points: float = 3.0) -> Attempt:
    return Attempt(code, Term.parse(term), Status.PASSED, points)


def failed(code: str, term: str) -> Attempt:
    return Attempt(code, Term.parse(term), Status.FAILED, 0.0)


def in_progress(code: str, term: str) -> Attempt:
    return Attempt(code, Term.parse(term), Status.IN_PROGRESS)


def student(program: str = "AI", *attempts: Attempt, student_id: int = 1) -> StudentRecord:
    return StudentRecord(student_id, program, tuple(attempts))


LEVEL1_SEM1 = ["GEN002", "BAS112", "BAS113", "BAS114", "GEN001", "CSC115", "BAS116"]
LEVEL1_SEM2 = ["GEN101", "BAS123", "CSC124", "CSC125", "BAS126", "AI127"]
LEVEL2_SEM1 = ["CSC222", "BAS221", "CSC214", "CSC223", "AI216", "AI215"]
LEVEL2_SEM2 = ["CSC213", "GENEL1", "AI224", "AI225", "CSC227"]
