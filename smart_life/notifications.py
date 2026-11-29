"""Optional notifications. Generated lazily when the user's client asks; deduplicated by key."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from .calendar_svc import occurrences
from .db import ex, jdump, jload, q
from .snapshot import Snapshot
from .texts import L
from .timeutil import fmt_date, fmt_dt, parse_dt


def _add(conn: sqlite3.Connection, user_id: int, now: datetime, kind: str, key: str, title: dict, body: dict, link: str = "") -> None:
    conn.execute(
        "INSERT OR IGNORE INTO notifications(user_id,kind,payload,link,dedupe_key,created_at) VALUES (?,?,?,?,?,?)",
        (user_id, kind, jdump({"title": title, "body": body}), link, key, fmt_dt(now)),
    )


def both(ar: str, en: str) -> dict:
    return {"ar": ar, "en": en}


def generate(conn: sqlite3.Connection, snap: Snapshot, risk: dict | None = None) -> None:
    s, now, uid = snap.settings, snap.now, snap.user_id
    if s["notif_event_reminders"]:
        mins = s["notif_minutes_before"]
        for o in occurrences(snap.events, snap.exceptions, now, now + timedelta(minutes=mins)):
            la, le = L("ar"), L("en")
            start = parse_dt(o["start_at"])
            if start >= now:
                _add(conn, uid, now, "event", f"ev:{o['key']}:{mins}",
                     both(f"{la.kind(o['kind'])} بعد قليل: {o['title']}", f"Upcoming {le.kind(o['kind'])}: {o['title']}"),
                     both(f"الساعة {la.time(start)}" + (f" في {o['location']}" if o["location"] else ""),
                          f"At {le.time(start)}" + (f" in {o['location']}" if o["location"] else "")), "calendar")
    if s["notif_task_deadlines"]:
        for it in snap.items:
            if it["status"] == "done" or it["due"] is None:
                continue
            if it["due"] < now:
                _add(conn, uid, now, "overdue", f"over:{it['key']}:{fmt_date(now.date())}",
                     both(f"متأخرة: {it['title']}", f"Overdue: {it['title']}"),
                     both("عدّى الموعد النهائي للمهمة دي", "This task is past its deadline"), "tasks")
            elif it["due"] - now <= timedelta(hours=24):
                _add(conn, uid, now, "deadline", f"due24:{it['key']}",
                     both(f"موعد قريب: {it['title']}", f"Due soon: {it['title']}"),
                     both(f"الموعد النهائي {L('ar').date(it['due'].date())} {L('ar').time(it['due'])}",
                          f"Due {L('en').date(it['due'].date())} {L('en').time(it['due'])}"), "tasks")
    if risk and s["notif_risk_alerts"] and risk["level"] == "high":
        _add(conn, uid, now, "risk", f"risk:{fmt_date(now.date())}:high",
             both("تنبيه: ضغط أكاديمي عالي", "Heads-up: high academic pressure"),
             both("افتح لوحة التحكم لتشوف الأسباب والحلول المقترحة", "Open the dashboard to see why and what to do"), "dashboard")
    if s["notif_project_alerts"]:
        for r in q(conn, "SELECT pt.id, pt.title, pt.due_at, p.name FROM project_tasks pt JOIN projects p ON p.id=pt.project_id "
                         "WHERE pt.assignee_id=? AND pt.status IN ('not_started','in_progress') AND pt.due_at < ?", (uid, fmt_dt(now))):
            _add(conn, uid, now, "project", f"pdelay:{r['id']}",
                 both(f"مهمة مشروع متأخرة: {r['title']}", f"Project task overdue: {r['title']}"),
                 both(f"في مشروع {r['name']}", f"In project {r['name']}"), "projects")
        for r in q(conn, "SELECT rp.id, rp.project_id, p.name FROM reallocation_proposals rp JOIN projects p ON p.id=rp.project_id "
                         "WHERE rp.status='pending' AND rp.id NOT IN (SELECT proposal_id FROM reallocation_votes WHERE user_id=?) "
                         "AND rp.project_id IN (SELECT project_id FROM project_members WHERE user_id=?)", (uid, uid)):
            _add(conn, uid, now, "vote", f"vote:{r['id']}",
                 both(f"مطلوب رأيك في توزيع مهام: {r['name']}", f"Your vote is needed on task allocation: {r['name']}"),
                 both("اقتراح جديد من وكيل الفريق", "New proposal from the team agent"), f"projects/{r['project_id']}")


def list_for_user(conn: sqlite3.Connection, user_id: int, lang: str, limit: int = 30) -> list[dict]:
    rows = q(conn, "SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit))
    out = []
    for r in rows:
        payload = jload(r["payload"], {})
        out.append({
            "id": r["id"], "kind": r["kind"], "read": bool(r["read"]), "link": r["link"], "created_at": r["created_at"],
            "title": payload.get("title", {}).get(lang, ""), "body": payload.get("body", {}).get(lang, ""),
        })
    return out
