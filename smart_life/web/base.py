"""Tiny framework layer: one SQLite connection per request, auth, CSRF header check, JSON errors."""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Optional

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from ..academic_svc import AcademicError
from ..agents.actions import ActionError
from ..crud import CrudError
from ..db import connect
from ..security import SESSION_COOKIE, user_for_token
from ..team_db import TeamError
from ..timeutil import now_local

log = logging.getLogger("smart_life")
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "smartlife"


class ApiError(Exception):
    def __init__(self, code: str, status: int = 400, field: Optional[str] = None):
        super().__init__(code)
        self.code, self.status, self.field = code, status, field


@dataclass
class Req:
    request: Request
    conn: sqlite3.Connection
    user: Optional[dict]
    body: dict
    now: datetime
    token: Optional[str]
    set_cookie: Optional[str] = None  # token to set
    clear_cookie: bool = False
    status: int = 200

    @property
    def uid(self) -> int:
        assert self.user is not None
        return self.user["id"]

    @property
    def lang(self) -> str:
        return "en" if (self.user or {}).get("lang") == "en" else "ar"

    def arg(self, name: str, default: Optional[str] = None) -> Optional[str]:
        return self.request.query_params.get(name, default)

    def int_arg(self, name: str, default: int, lo: int, hi: int) -> int:
        try:
            v = int(self.request.query_params.get(name, default))
        except (TypeError, ValueError):
            raise ApiError("BAD_NUMBER", 400, name) from None
        return max(lo, min(hi, v))

    def path_int(self, name: str) -> int:
        try:
            return int(self.request.path_params[name])
        except (KeyError, ValueError):
            raise ApiError("NOT_FOUND", 404) from None

    def require(self, *names: str) -> None:
        for n in names:
            if self.body.get(n) in (None, ""):
                raise ApiError("REQUIRED", 400, n)


def api(fn: Callable[[Req], Any], auth: bool = True) -> Callable:
    """Wrap a sync handler: parse JSON, authenticate, run in a thread, commit or roll back."""

    async def endpoint(request: Request) -> JSONResponse:
        body: dict = {}
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get(CSRF_HEADER) != CSRF_VALUE:
                return _err("CSRF_REJECTED", 403)
            raw = await request.body()
            if len(raw) > 2_000_000:
                return _err("PAYLOAD_TOO_LARGE", 413)
            if raw:
                try:
                    body = json.loads(raw)
                except ValueError:
                    return _err("BAD_JSON", 400)
                if not isinstance(body, dict):
                    return _err("BAD_JSON", 400)
        token = request.cookies.get(SESSION_COOKIE)
        db_path = request.app.state.db_path
        return await run_in_threadpool(_run, fn, request, body, token, db_path, auth)

    return endpoint


def _run(fn: Callable[[Req], Any], request: Request, body: dict, token: Optional[str], db_path: str, auth: bool) -> JSONResponse:
    conn = connect(db_path)
    try:
        now = now_local()
        user = user_for_token(conn, token, now)
        if auth and user is None:
            conn.commit()
            return _err("UNAUTHENTICATED", 401)
        r = Req(request, conn, user, body, now, token)
        out = fn(r)
        conn.commit()
        resp = JSONResponse(out if out is not None else {"ok": True}, status_code=r.status)
        _cookies(resp, r, request)
        return resp
    except ApiError as e:
        conn.rollback()
        return _err(e.code, e.status, e.field)
    except (CrudError, AcademicError, TeamError, ActionError) as e:
        conn.rollback()
        return _err(e.code, getattr(e, "status", 400), getattr(e, "field", None))
    except sqlite3.IntegrityError:
        conn.rollback()
        return _err("CONFLICT", 409)
    except Exception:  # never leak internals
        conn.rollback()
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return _err("INTERNAL_ERROR", 500)
    finally:
        conn.close()


def _cookies(resp: JSONResponse, r: Req, request: Request) -> None:
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    if r.set_cookie:
        resp.set_cookie(SESSION_COOKIE, r.set_cookie, max_age=30 * 86400, httponly=True, samesite="lax", secure=secure, path="/")
    if r.clear_cookie:
        resp.delete_cookie(SESSION_COOKIE, path="/")


def _err(code: str, status: int, field: Optional[str] = None) -> JSONResponse:
    err: dict = {"code": code}
    if field:
        err["field"] = field
    return JSONResponse({"error": err}, status_code=status)
