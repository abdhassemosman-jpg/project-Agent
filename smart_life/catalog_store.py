"""The regulation lives in the database as structured data (courses, prerequisites, plans).

``seed_regulation`` writes ``catalog_data.py`` into the tables; ``load_catalog`` builds the validated
``Catalog`` back from the tables, so an admin could later edit the regulation in the database.
"""

from __future__ import annotations

import sqlite3

from .academic import catalog_data as data
from .academic.catalog import Catalog, Course, PlanTerm, Program, Slot, build_sphinx_catalog
from .db import ex, q

REGULATION_VERSION = "sphinx-cai-guide-1"
SOURCE = "Student Guide - Faculty of Computers and Artificial Intelligence, Sphinx University"
PROGRAM_NAMES_AR = {"AI": "الذكاء الاصطناعي", "BIO": "المعلوماتية الحيوية", "SEC": "الأمن السيبراني"}


def seed_regulation(conn: sqlite3.Connection, today: str, force: bool = False) -> bool:
    """Create or refresh regulation tables. Returns True when it wrote something."""
    row = conn.execute("SELECT value FROM regulation_meta WHERE key='version'").fetchone()
    if row and row[0] == REGULATION_VERSION and not force:
        return False
    catalog = build_sphinx_catalog()
    for table in ("elective_pool_courses", "plan_slots", "prerequisites", "courses", "programs"):
        conn.execute(f"DELETE FROM {table}")
    for c in catalog.courses.values():
        ex(conn, "INSERT INTO courses(code,name,credits,source,updated_at) VALUES (?,?,?,?,?)",
           (c.code, c.name, c.credits, SOURCE, today))
    for c in catalog.courses.values():
        for pre in c.prerequisites:
            ex(conn, "INSERT INTO prerequisites(course_code,prereq_code) VALUES (?,?)", (c.code, pre))
    for p in catalog.programs.values():
        ex(conn, "INSERT INTO programs(code,name,name_ar,total_hours,project1,project2) VALUES (?,?,?,?,?,?)",
           (p.code, p.name, PROGRAM_NAMES_AR.get(p.code, p.name), p.total_hours, *p.graduation_project))
        for t in p.terms:
            for pos, s in enumerate(t.slots):
                ex(conn, "INSERT INTO plan_slots(program_code,level,semester,position,course_code,pool,label,credits) "
                         "VALUES (?,?,?,?,?,?,?,?)", (p.code, t.level, t.semester, pos, s.course_code, s.pool, s.label, s.credits))
        for pool, codes in p.elective_pools.items():
            for code in codes:
                ex(conn, "INSERT INTO elective_pool_courses(program_code,pool,course_code) VALUES (?,?,?)", (p.code, pool, code))
    conn.execute("INSERT OR REPLACE INTO regulation_meta(key,value) VALUES ('version',?)", (REGULATION_VERSION,))
    conn.execute("INSERT OR REPLACE INTO regulation_meta(key,value) VALUES ('source',?)", (SOURCE,))
    conn.execute("INSERT OR REPLACE INTO regulation_meta(key,value) VALUES ('updated_at',?)", (today,))
    return True


def load_catalog(conn: sqlite3.Connection) -> Catalog:
    prereqs: dict[str, list[str]] = {}
    for r in q(conn, "SELECT course_code, prereq_code FROM prerequisites ORDER BY rowid"):
        prereqs.setdefault(r["course_code"], []).append(r["prereq_code"])
    courses = [
        Course(r["code"], r["name"], r["credits"], tuple(prereqs.get(r["code"], ())))
        for r in q(conn, "SELECT code,name,credits FROM courses ORDER BY rowid")
    ]
    pools: dict[str, dict[str, list[str]]] = {}
    for r in q(conn, "SELECT program_code,pool,course_code FROM elective_pool_courses ORDER BY rowid"):
        pools.setdefault(r["program_code"], {}).setdefault(r["pool"], []).append(r["course_code"])
    programs = []
    for p in q(conn, "SELECT * FROM programs ORDER BY rowid"):
        grouped: dict[tuple[int, int], list[Slot]] = {}
        for s in q(conn, "SELECT * FROM plan_slots WHERE program_code=? ORDER BY level,semester,position", (p["code"],)):
            grouped.setdefault((s["level"], s["semester"]), []).append(
                Slot(credits=s["credits"], course_code=s["course_code"], pool=s["pool"], label=s["label"] or "")
            )
        terms = tuple(PlanTerm(lv, sem, tuple(slots)) for (lv, sem), slots in sorted(grouped.items()))
        programs.append(Program(
            code=p["code"], name=p["name"], total_hours=p["total_hours"], terms=terms,
            elective_pools={k: tuple(v) for k, v in pools.get(p["code"], {}).items()},
            graduation_project=(p["project1"], p["project2"]),
        ))
    return Catalog(courses, programs)


def regulation_info(conn: sqlite3.Connection) -> dict:
    return {r["key"]: r["value"] for r in q(conn, "SELECT key,value FROM regulation_meta")}
