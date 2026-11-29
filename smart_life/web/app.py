"""Starlette application factory: JSON API under /api, static frontend at /."""

from __future__ import annotations

import os
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from ..catalog_store import seed_regulation
from ..db import DEFAULT_DB_PATH, connect, init_db
from ..timeutil import now_local
from . import routes_core as C, routes_data as D, routes_team_ai as T
from .base import api

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "static"

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


class Security(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        resp: Response = await call_next(request)
        resp.headers["Content-Security-Policy"] = CSP
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp


def _routes() -> list[Route]:
    R = []

    def add(path: str, fn, methods: list[str], auth: bool = True):
        R.append(Route("/api" + path, api(fn, auth), methods=methods))

    add("/health", lambda r: {"status": "ok", "time": r.now.isoformat()}, ["GET"], auth=False)
    add("/auth/register", C.register, ["POST"], auth=False)
    add("/auth/login", C.login, ["POST"], auth=False)
    add("/auth/logout", C.logout, ["POST"])
    add("/auth/password", C.change_password, ["POST"])
    add("/me", C.me, ["GET"])
    add("/me", C.update_me, ["PATCH"])
    add("/me", C.delete_account, ["DELETE"])
    add("/settings", C.get_settings, ["GET"])
    add("/settings", C.patch_settings, ["PATCH"])
    add("/export", C.export_data, ["GET"])
    add("/audit", C.audit_log, ["GET"])
    add("/dashboard", C.dashboard, ["GET"])
    add("/notifications", C.list_notifications, ["GET"])
    add("/notifications/read-all", C.read_all_notifications, ["POST"])
    add("/notifications/{id:int}/read", C.read_notification, ["POST"])
    # academic
    add("/academic/overview", D.ac_overview, ["GET"])
    add("/academic/catalog", D.ac_catalog, ["GET"])
    add("/academic/regulation", D.ac_regulation, ["GET"])
    add("/academic/profile", D.ac_set_profile, ["PUT"])
    add("/academic/records", D.ac_records, ["GET"])
    add("/academic/records", D.ac_upsert_record, ["POST"])
    add("/academic/records/{id:int}", D.ac_delete_record, ["DELETE"])
    add("/academic/plan", D.ac_scenarios, ["GET"])
    add("/academic/validate", D.ac_validate, ["POST"])
    add("/academic/prereq/{code}", D.ac_prereq, ["GET"])
    add("/academic/wishlist", D.ac_get_wishlist, ["GET"])
    add("/academic/wishlist", D.ac_set_wishlist, ["PUT"])
    # calendar
    add("/calendar", D.cal_range, ["GET"])
    add("/calendar/conflicts", D.cal_conflicts, ["GET"])
    add("/events", D.ev_list, ["GET"])
    add("/events", D.ev_create, ["POST"])
    add("/events/{id:int}", D.ev_update, ["PATCH"])
    add("/events/{id:int}", D.ev_delete, ["DELETE"])
    add("/events/{id:int}/cancel", D.ev_cancel, ["POST"])
    add("/events/{id:int}/restore", D.ev_restore, ["POST"])
    # tasks / planner
    add("/tasks", D.tasks_list, ["GET"])
    add("/tasks", D.task_create, ["POST"])
    add("/tasks/{id:int}", D.task_update, ["PATCH"])
    add("/tasks/{id:int}", D.task_delete, ["DELETE"])
    add("/tasks/{id:int}/status", D.task_status, ["POST"])
    add("/planner", D.plan_preview, ["GET"])
    add("/planner/apply", D.plan_apply, ["POST"])
    add("/planner/pace", D.pace, ["GET"])
    add("/blocks/{id:int}/done", D.blocks_toggle, ["POST"])
    # habits / risk
    add("/habits", D.habits_list, ["GET"])
    add("/habits", D.habit_create, ["POST"])
    add("/habits/weekly", D.habits_weekly, ["GET"])
    add("/habits/{id:int}", D.habit_update, ["PATCH"])
    add("/habits/{id:int}", D.habit_delete, ["DELETE"])
    add("/habits/{id:int}/log", D.habit_log, ["POST"])
    add("/risk", D.risk_get, ["GET"])
    # projects
    add("/projects", T.projects_list, ["GET"])
    add("/projects", T.project_create, ["POST"])
    add("/projects/{id:int}", T.project_get, ["GET"])
    add("/projects/{id:int}", T.project_delete, ["DELETE"])
    add("/projects/{id:int}/members", T.member_add, ["POST"])
    add("/projects/{id:int}/members/me", T.member_skills, ["PATCH"])
    add("/projects/{id:int}/members/{uid:int}", T.member_remove, ["DELETE"])
    add("/projects/{id:int}/tasks", T.ptask_create, ["POST"])
    add("/projects/{id:int}/ai/split", T.split_preview, ["GET"])
    add("/projects/{id:int}/ai/split", T.split_apply, ["POST"])
    add("/projects/{id:int}/ai/allocate", T.allocate_preview, ["GET"])
    add("/projects/{id:int}/ai/allocate", T.allocate_propose, ["POST"])
    add("/projects/{id:int}/proposals", T.proposals_list, ["GET"])
    add("/project-tasks/{id:int}", T.ptask_update, ["PATCH"])
    add("/project-tasks/{id:int}/status", T.ptask_status, ["POST"])
    add("/project-tasks/{id:int}/assign", T.ptask_assign, ["POST"])
    add("/proposals/{pid:int}/vote", T.proposal_vote, ["POST"])
    # AI
    add("/ai/chat", T.ai_chat, ["POST"])
    add("/ai/history", T.ai_history, ["GET"])
    add("/ai/history", C.clear_ai_history, ["DELETE"])
    add("/ai/proposals", T.ai_pending, ["GET"])
    add("/ai/proposals/{id:int}/accept", T.ai_accept, ["POST"])
    add("/ai/proposals/{id:int}/reject", T.ai_reject, ["POST"])

    async def api_404(request):
        return JSONResponse({"error": {"code": "NOT_FOUND"}}, status_code=404)

    R.append(Route("/api/{rest:path}", api_404, methods=["GET", "POST", "PUT", "PATCH", "DELETE"]))

    async def index(request):
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    R.append(Route("/", index))
    return R


def create_app(db_path: str | None = None) -> Starlette:
    path = db_path or os.environ.get("DATABASE_PATH") or DEFAULT_DB_PATH
    init_db(path)
    conn = connect(path)
    try:
        seed_regulation(conn, now_local().date())
        conn.commit()
    finally:
        conn.close()
    app = Starlette(routes=_routes() + [Mount("/", app=StaticFiles(directory=str(STATIC)), name="static")])
    app.add_middleware(Security)
    app.state.db_path = path
    return app
