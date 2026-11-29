"""Demo data.  python seed.py [--reset]   ->  demo accounts (password: demo12345):
   ali@demo.test (student with schedule, tasks, habits, academic record), sara@demo.test, omar@demo.test (teammates)."""

from __future__ import annotations

import os
import sys
from datetime import timedelta

from smart_life import crud, team, team_db
from smart_life.academic_svc import AcademicService
from smart_life.catalog_store import seed_regulation
from smart_life.db import DEFAULT_DB_PATH, connect, ex, init_db, q1
from smart_life.security import hash_password
from smart_life.snapshot import load_settings
from smart_life.timeutil import at, fmt_dt, now_local

PASSWORD = "demo12345"


def user(conn, email: str, name: str, lang: str, now) -> int:
    row = q1(conn, "SELECT id FROM users WHERE email=?", (email,))
    if row:
        return row["id"]
    uid = ex(conn, "INSERT INTO users(email,name,password_hash,lang,created_at) VALUES (?,?,?,?,?)", (email, name, hash_password(PASSWORD), lang, fmt_dt(now)))
    load_settings(conn, uid)
    return uid


def main() -> None:
    path = os.environ.get("DATABASE_PATH") or DEFAULT_DB_PATH
    if "--reset" in sys.argv and os.path.exists(path):
        os.remove(path)
    init_db(path)
    conn = connect(path)
    now = now_local()
    seed_regulation(conn, now.date())
    if q1(conn, "SELECT id FROM users WHERE email='ali@demo.test'"):
        print("Demo data already present (use --reset to rebuild).")
        return
    ali, sara, omar = user(conn, "ali@demo.test", "Ali", "ar", now), user(conn, "sara@demo.test", "Sara", "ar", now), user(conn, "omar@demo.test", "Omar", "en", now)
    today = now.date()
    week = today - timedelta(days=(today.weekday() + 2) % 7)  # last Saturday

    # academic record: finished level 1 and part of level 2 (program AI)
    svc = AcademicService(conn)
    svc.set_profile(ali, "AI", "20240123", today)
    prog = svc.catalog.program("AI")
    grades = ["A", "B+", "B", "A-", "B", "C+", "B+", "A", "B", "B+"]
    n = 0
    for i, term in enumerate(prog.terms[:2]):
        for slot in term.slots:
            if slot.course_code:
                svc.upsert_record(ali, slot.course_code, 2024 if i == 0 else 2025, 3 if i == 0 else 1, "passed", grades[n % len(grades)])
                n += 1
    for slot in prog.terms[2].slots:
        if slot.course_code:
            svc.upsert_record(ali, slot.course_code, 2025, 3, "in_progress", None)

    # weekly schedule (Sat..Thu pattern) with some course codes
    sched = [("lecture", "Algorithms", "CSC222", 0, 9, 11, "Hall 3"), ("lecture", "Machine Learning", "AI216", 1, 11, 13, "Hall 1"),
             ("lab", "ML Lab", "AI216", 2, 10, 12, "Lab 4"), ("section", "Networks Section", "CSC214", 3, 9, 10, "Room 12"),
             ("lecture", "Computer Networks", "CSC214", 4, 12, 14, "Hall 2")]
    for kind, title, code, off, h1, h2, loc in sched:
        d = week + timedelta(days=off)
        crud.create_event(conn, ali, {"kind": kind, "title": title, "course_code": code, "start_at": fmt_dt(at(d, h1 * 60)), "end_at": fmt_dt(at(d, h2 * 60)),
                                      "repeat": "weekly", "location": loc}, now)
    quiz_day = today + timedelta(days=3)
    crud.create_event(conn, ali, {"kind": "quiz", "title": "Quiz Algorithms", "course_code": "CSC222", "start_at": fmt_dt(at(quiz_day, 10 * 60)), "end_at": fmt_dt(at(quiz_day, 10 * 60 + 45))}, now)
    crud.create_event(conn, ali, {"kind": "exam", "title": "Midterm Networks", "course_code": "CSC214", "start_at": fmt_dt(at(today + timedelta(days=9), 12 * 60)),
                                  "end_at": fmt_dt(at(today + timedelta(days=9), 14 * 60))}, now)

    # tasks, including finished ones with measured time (feeds the pace/self-reflection model)
    for title, code, est, actual, days_ago in [("Lab 1 report", "AI216", 60, 95, 12), ("Networks quiz prep", "CSC214", 90, 120, 9), ("Algorithms homework 2", "CSC222", 120, 170, 6), ("Reading chapter 3", "CSC222", 60, 80, 4)]:
        t = crud.create_task(conn, ali, {"title": title, "course_code": code, "est_minutes": est, "due_at": fmt_dt(at(today - timedelta(days=days_ago - 1), 17 * 60))}, now - timedelta(days=days_ago + 2))
        conn.execute("UPDATE tasks SET status='done', started_at=?, completed_at=?, actual_minutes=? WHERE id=?",
                     (fmt_dt(at(today - timedelta(days=days_ago), 9 * 60)), fmt_dt(at(today - timedelta(days=days_ago), 12 * 60)), actual, t["id"]))
    for title, code, est, prio, due in [("Algorithms assignment 3", "CSC222", 180, 1, 2), ("ML mini project proposal", "AI216", 120, 2, 4), ("Networks lab sheet", "CSC214", 90, 2, 5), ("Revise ML lecture notes", "AI216", 60, 3, 8)]:
        crud.create_task(conn, ali, {"title": title, "course_code": code, "est_minutes": est, "priority": prio, "due_at": fmt_dt(at(today + timedelta(days=due), 18 * 60))}, now)

    # habits + a week of logs
    gym = crud.create_habit(conn, ali, {"name": "Gym", "category": "exercise", "days": [1, 3, 5, 7], "preferred_time": "18:30", "duration_min": 60}, now - timedelta(days=20))
    read = crud.create_habit(conn, ali, {"name": "Reading", "category": "reading", "preferred_time": "21:30", "duration_min": 30}, now - timedelta(days=20))
    crud.create_habit(conn, ali, {"name": "Sleep", "category": "sleep", "preferred_time": "23:30", "duration_min": 480}, now - timedelta(days=20))
    for i in range(1, 8):
        d = today - timedelta(days=i)
        crud.log_habit(conn, ali, read["id"], d.isoformat(), i % 3 != 0, None, now)
        if d.isoweekday() in (1, 3, 5, 7):
            crud.log_habit(conn, ali, gym["id"], d.isoformat(), i % 2 == 0, None, now)

    # team project with split + allocation applied
    skills = {ali: "python sql backend", sara: "react css design", omar: "writing presentation testing"}
    pid = team_db.create_project(conn, ali, "Library Management Web App", "Web system to manage books, members and loans", "Auth, catalog, loans, reports", fmt_dt(at(today + timedelta(days=28), 23 * 60)), now - timedelta(days=5), skills[ali])
    team_db.add_member(conn, pid, "sara@demo.test", skills[sara], now, ali)
    team_db.add_member(conn, pid, "omar@demo.test", skills[omar], now, ali)
    team_db.insert_split(conn, pid, team.split_project("Library Management Web App", "Web system", "", at(today + timedelta(days=28), 23 * 60), now, "en"), now)
    alloc = team_db.propose_allocation(conn, pid, now)
    for c in alloc["changes"]:
        team_db.assign(conn, c["task_id"], c["to"], ali, now, "agent")
    first = conn.execute("SELECT id, assignee_id FROM project_tasks WHERE project_id=? ORDER BY id LIMIT 1", (pid,)).fetchone()
    team_db.set_status(conn, first["id"], "done", first["assignee_id"], now, 200)
    conn.commit()
    print(f"Seeded {path}. Login: ali@demo.test / {PASSWORD}  (also sara@demo.test, omar@demo.test)")


if __name__ == "__main__":
    main()
