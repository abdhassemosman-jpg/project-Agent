"""End-to-end API tests against a live server (privacy, permissions, CSRF, agent approval flow)."""
import os, threading, time, socket, tempfile
import pytest, requests, uvicorn

os.environ["APP_FAKE_NOW"] = "2026-11-19T09:00"
from smart_life.web.app import create_app  # noqa: E402


@pytest.fixture(scope="module")
def base():
    sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close()
    db = os.path.join(tempfile.mkdtemp(), "t.db")
    srv = uvicorn.Server(uvicorn.Config(create_app(db), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start(); time.sleep(1.5)
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True


def client(base, name, email):
    s = requests.Session(); s.headers["X-Requested-With"] = "smartlife"
    r = s.post(base + "/api/auth/register", json={"name": name, "email": email, "password": "password123", "lang": "en"})
    assert r.status_code == 201, r.text
    return s


def test_auth_and_csrf(base):
    s = requests.Session()
    assert s.get(base + "/api/me").status_code == 401
    assert s.post(base + "/api/tasks", json={"title": "x"}).status_code in (401, 403)
    c = client(base, "A", "a@t.com")
    assert c.get(base + "/api/me").status_code == 200
    r = requests.Session(); r.cookies.update(c.cookies)
    assert r.post(base + "/api/tasks", json={"title": "x"}).status_code == 403  # no CSRF header
    assert "content-security-policy" in {k.lower() for k in requests.get(base + "/").headers}


def test_wrong_password_and_duplicate(base):
    client(base, "B", "b@t.com")
    s = requests.Session(); s.headers["X-Requested-With"] = "smartlife"
    assert s.post(base + "/api/auth/login", json={"email": "b@t.com", "password": "nope-nope"}).status_code == 401
    assert s.post(base + "/api/auth/register", json={"name": "B", "email": "b@t.com", "password": "password123"}).status_code == 409


def test_tasks_isolated_between_users(base):
    a = client(base, "A2", "a2@t.com"); b = client(base, "B2", "b2@t.com")
    rr = a.post(base + "/api/tasks", json={"title": "secret", "due_at": "2026-11-25T10:00", "est_minutes": 60}).json(); tid = rr.get("id") or rr["task"]["id"]
    assert all(t["title"] != "secret" for t in b.get(base + "/api/tasks").json()["items"])
    assert b.delete(base + f"/api/tasks/{tid}").status_code == 404


def test_team_privacy_and_non_member(base):
    o = client(base, "Owner", "o@t.com"); m = client(base, "Mate", "m@t.com"); x = client(base, "Out", "x@t.com")
    o.put(base + "/api/academic/profile", json={"program_code": "AI"})
    m.post(base + "/api/events", json={"kind": "exam", "title": "PRIVATE-EXAM", "start_at": "2026-11-21T10:00", "end_at": "2026-11-21T12:00"})
    pid = o.post(base + "/api/projects", json={"name": "P", "deadline": "2026-12-20T23:00", "description": "web"}).json()["id"]
    assert o.post(base + f"/api/projects/{pid}/members", json={"email": "m@t.com"}).status_code in (200, 201)
    blob = o.get(base + f"/api/projects/{pid}").text
    assert "PRIVATE-EXAM" not in blob and "exam" not in o.get(base + f"/api/projects/{pid}").json().get("members", [{}])[0].keys()
    assert x.get(base + f"/api/projects/{pid}").status_code == 404


def test_agent_never_mutates_without_accept(base):
    c = client(base, "Ag", "ag@t.com")
    before = len(c.get(base + "/api/tasks").json()["items"])
    r = c.post(base + "/api/ai/chat", json={"message": "ضيف مهمة مذاكرة الشبكات بكرة الساعة 5"}).json()
    assert len(c.get(base + "/api/tasks").json()["items"]) == before
    props = [p for p in r.get("proposals", [])] or c.get(base + "/api/ai/history").json().get("proposals", [])
    assert props, r
    pid = props[0]["id"]
    assert c.post(base + f"/api/ai/proposals/{pid}/accept", json={}).status_code == 200
    assert len(c.get(base + "/api/tasks").json()["items"]) == before + 1


def test_permission_off_blocks_agent(base):
    c = client(base, "Pm", "pm@t.com")
    assert c.patch(base + "/api/settings", json={"perm_tasks": False}).status_code == 200
    c.post(base + "/api/ai/chat", json={"message": "ضيف مهمة تقرير بكرة"})
    assert len(c.get(base + "/api/tasks").json()["items"]) == 0


def test_passed_course_not_recorded_or_suggested_again(base):
    c = client(base, "Ac", "ac@t.com")
    c.put(base + "/api/academic/profile", json={"program_code": "AI"})
    rec = {"course_code": "CSC115", "term_year": 2025, "term_season": 1, "status": "passed", "letter": "B"}
    assert c.post(base + "/api/academic/records", json=rec).status_code in (200, 201)
    again = c.post(base + "/api/academic/records", json={**rec, "term_year": 2026})
    assert again.status_code == 400 and again.json()["error"]["code"] == "ALREADY_PASSED"
    ov = c.get(base + "/api/academic/overview").json()
    assert "CSC115" in ov["passed_codes"]
    assert all(x["code"] != "CSC115" for x in ov["remaining"]["courses"])
    sc = c.get(base + "/api/academic/scenarios").json()
    assert "CSC115" not in str(sc)
