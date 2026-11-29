"""Agent runtime: context, ReAct-style trace, inter-agent bus and the tool allowlist.

Agents never touch the database directly. They call *tools* from a fixed allowlist (read-only
computations over the user's own data) and return *proposals*; nothing changes until the student accepts
a proposal, and only then does ``actions.execute`` run, through the same validated code as the manual UI.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Optional

from ..snapshot import Snapshot, load_snapshot
from ..texts import L


class AgentError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code, self.detail = code, detail


class ToolDenied(AgentError):
    """The agent asked for a tool that is not on its allowlist."""


class PermissionOff(AgentError):
    """The student switched this data area off for the AI agents in Settings."""


SCOPE_SETTING = {
    "calendar": "perm_calendar", "tasks": "perm_tasks", "habits": "perm_habits",
    "projects": "perm_projects", "academic": "perm_academic",
}

# which tools each agent may call (least privilege)
ALLOWLIST: dict[str, set[str]] = {
    "orchestrator": {"calendar.occurrences"},
    "planner": {"calendar.occurrences", "calendar.find_event", "calendar.conflicts", "tasks.list_open", "plan.compute",
                "risk.assess", "pace.reflection", "tasks.find", "habits.find"},
    "habit": {"habits.adherence", "habits.list", "calendar.occurrences", "habits.find"},
    "advisor": {"academic.overview", "academic.scenarios", "academic.validate", "academic.prereq"},
    "team": {"projects.list", "projects.summary", "projects.split", "projects.allocate", "projects.rebalance"},
}


@dataclass
class Ctx:
    conn: sqlite3.Connection
    user: dict
    lang: str
    now: datetime
    trace: list[dict] = field(default_factory=list)
    bus: list[dict] = field(default_factory=list)
    _snap: Optional[Snapshot] = None
    _settings: Optional[dict] = None

    @property
    def l(self) -> L:
        return L(self.lang)

    @property
    def uid(self) -> int:
        return self.user["id"]

    def snap(self) -> Snapshot:
        if self._snap is None:
            self._snap = load_snapshot(self.conn, self.uid, self.now)
        return self._snap

    def settings(self) -> dict:
        return self.snap().settings

    def step(self, agent: str, kind: str, ar: str, en: str, **extra: Any) -> None:
        """kind: thought | action | observation | message | question | decision"""
        self.trace.append({"i": len(self.trace) + 1, "agent": agent, "kind": kind, "text": self.l(ar, en), **extra})

    def send(self, sender: str, receiver: str, topic: str, payload: dict, ar: str, en: str) -> None:
        self.bus.append({"from": sender, "to": receiver, "topic": topic, "payload": payload})
        self.step(sender, "message", ar, en, to=receiver, topic=topic)


@dataclass
class ToolOut:
    data: Any
    ar: str
    en: str


Tool = Callable[..., ToolOut]
REGISTRY: dict[str, tuple[str, Tool]] = {}


def tool(name: str, scope: str):
    def deco(fn: Tool) -> Tool:
        REGISTRY[name] = (scope, fn)
        return fn
    return deco


def call(ctx: Ctx, agent: str, name: str, **args: Any) -> Any:
    if name not in ALLOWLIST.get(agent, set()) or name not in REGISTRY:
        ctx.step(agent, "decision", f"رفضت أداة غير مسموحة: {name}", f"Blocked tool outside my allowlist: {name}", tool=name, blocked=True)
        raise ToolDenied(name)
    scope, fn = REGISTRY[name]
    if not ctx.settings().get(SCOPE_SETTING[scope], 1):
        ctx.step(agent, "decision", f"صلاحية {scope} مقفولة من الإعدادات، فمش هقرا البيانات دي", f"The {scope} permission is off in Settings, so I will not read that data",
                 tool=name, blocked=True)
        raise PermissionOff(scope)
    ctx.step(agent, "action", f"أستخدم الأداة {name}", f"Calling tool {name}", tool=name, args=_brief(args))
    out = fn(ctx, **args)
    ctx.step(agent, "observation", out.ar, out.en, tool=name)
    return out.data


def _brief(args: dict) -> dict:
    return {k: (v if isinstance(v, (str, int, float, bool, type(None))) else "…") for k, v in args.items()}


# ---------------------------------------------------------------------------------- results
@dataclass
class Draft:
    """A change an agent proposes. ``actions`` run only after the student accepts."""
    title: str
    summary: str
    actions: list[dict]
    destructive: bool = False
    options: Optional[list[dict]] = None  # alternatives: [{id,title,summary,actions}]
    preview: dict = field(default_factory=dict)


@dataclass
class Result:
    reply: str
    drafts: list[Draft] = field(default_factory=list)
    data: dict = field(default_factory=dict)
    awaiting: Optional[dict] = None  # {"intent","entities","need", "candidates"?}
    agent: str = "orchestrator"
