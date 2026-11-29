"""Academic advisor: pure regulation rules, catalog data, and the advisor service."""

from .advisor import AdvisorService
from .catalog import Catalog, build_sphinx_catalog
from .domain import Attempt, Season, Status, StudentRecord, Term
from .regulation import RegulationConfig

__all__ = [
    "AdvisorService",
    "Attempt",
    "Catalog",
    "RegulationConfig",
    "Season",
    "Status",
    "StudentRecord",
    "Term",
    "build_sphinx_catalog",
]
