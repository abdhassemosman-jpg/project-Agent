"""Optional LLM fallback for requests the rule-based NLU does not recognise.

Privacy: only the user's single message text and today's date are sent, never tasks, grades or
calendar data. It is used only if the student enabled it in Settings AND ANTHROPIC_API_KEY is set.
It only classifies the request; all calculations and changes still go through the rule-based agents.
NOTE: this path needs network access and a real key; it has not been exercised against the live API.
"""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Optional

INTENTS = ("today_priorities", "plan_day", "quiz_study_plan", "lecture_cancelled", "add_task", "urgent_task", "add_event", "conflicts", "risk",
           "weekly_summary", "delete", "habit_add", "remaining_courses", "plan_next_semester", "check_prereq", "split_project", "allocate_tasks", "delay_check", "help")


def available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def classify(text: str, today: str, timeout: float = 8.0) -> Optional[dict]:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    prompt = (f"Classify this student request (Egyptian Arabic or English). Today is {today}. Reply with JSON only: "
              '{"intent": one of ' + json.dumps(INTENTS) + ', "title": string or null, "date": "YYYY-MM-DD" or null, "time": "HH:MM" or null, "duration_minutes": number or null}.\n'
              f"Request: {text[:500]}")
    body = json.dumps({"model": os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5"), "max_tokens": 200, "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, method="POST",
                                 headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (fixed https URL)
            out = json.loads(r.read())
        raw = "".join(b.get("text", "") for b in out.get("content", []))
        data = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
    except Exception:
        return None
    if data.get("intent") not in INTENTS:
        return None
    ent = {}
    if data.get("date"):
        ent["date"] = str(data["date"])[:10]
    if data.get("time"):
        ent["time"] = str(data["time"])[:5]
    if isinstance(data.get("duration_minutes"), (int, float)):
        ent["duration"] = int(data["duration_minutes"])
    if data.get("title"):
        ent["title"] = str(data["title"])[:200]
    return {"intent": data["intent"], "entities": ent}
