"""Task 1.8: demo web adapter."""

import pytest
from fastapi.testclient import TestClient

from app import web
from tests.fakes import fixed


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(web, "SESSIONS", web.Store())
    with TestClient(web.app) as c:  # runs startup: loads and validates the KB
        yield c


def say(client, text, sid="session-0001", mid=None, **understood):
    import app.web as w
    w.UNDERSTANDER = fixed(**understood) if understood else fixed(intent="greeting")
    try:
        r = client.post("/api/chat", json={"session_id": sid, "message_id": mid, "text": text})
    finally:
        w.UNDERSTANDER = None
    assert r.status_code == 200, r.text
    return r.json()


def test_page_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "<title>Umrah enquiry demo</title>" in r.text


def test_info_reports_agency_and_dummy_data(client):
    i = client.get("/api/info").json()
    assert i["agency"] == "Al-Noor Travels & Tours" and i["dummy"] is True


def test_reply_with_blocks_and_debug(client):
    d = say(client, "jeddah ka ticket kitne ka hai", intent="office_business",
            reason_code="flight_booking", language="ur-roman")
    assert "021-3456 7890" in d["reply"]["text"]
    assert [b["kind"] for b in d["reply"]["blocks"]] == ["contact", "location"]
    assert d["debug"]["template_id"] == "T7" and d["debug"]["validation"]["numbers_ok"] is True


def test_long_message_sets_session_language(client):
    say(client, "umrah packages ke rate kya hain", intent="package_list", language="ur-roman")
    d = say(client, "ok", intent="acknowledgement", language="en")
    assert d["language"] == "ur-roman"
    assert d["reply"]["text"] == "Theek hai. Koi aur sawal ho to poochein."


def test_short_first_message_does_not_set_language(client):
    d = say(client, "ok", intent="acknowledgement", language="en")
    assert d["language"] is None


def test_explicit_switch_sets_language(client):
    say(client, "umrah packages ke rate kya hain", intent="package_list", language="ur-roman")
    d = say(client, "English please", intent="package_list", language="en", language_switch="en")
    assert d["language"] == "en" and d["reply"]["text"].startswith("We currently have")


def test_history_kept_per_session(client):
    say(client, "salam", sid="session-aaaa")
    say(client, "hello", sid="session-bbbb")
    s = web.SESSIONS.get("session-aaaa")
    assert [t.role for t in s.history] == ["user", "bot"] and s.history[0].text == "salam"


def test_duplicate_message_id_gets_no_reply(client):
    say(client, "salam", mid="m-1")
    d = say(client, "salam", mid="m-1")
    assert d["reply"] is None and d["debug"]["exit_reason"] == "duplicate"


def test_reset_forgets_the_session(client):
    say(client, "umrah packages ke rate kya hain", intent="package_list", language="ur-roman")
    client.post("/api/reset", json={"session_id": "session-0001"})
    assert web.SESSIONS.get("session-0001").language is None


def test_overlong_message_rejected(client):
    r = client.post("/api/chat", json={"session_id": "session-0001", "text": "x" * 1001})
    assert r.status_code == 422


def test_works_when_host_skips_startup(monkeypatch):
    # Serverless hosts may not run the lifespan hook: the KB loads on first use.
    monkeypatch.setattr(web, "KB", web.KBHolder())
    c = TestClient(web.app)  # no "with": startup does not run
    assert c.get("/api/info").json()["agency"] == "Al-Noor Travels & Tours"


def test_root_entrypoint_exposes_the_app():
    import main
    assert main.app is web.app


def test_unwritable_trace_does_not_break_a_reply(client, monkeypatch, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv("TRACE_FILE", str(blocker / "traces.jsonl"))  # parent is a file
    d = say(client, "salam")
    assert d["reply"]["text"]


def test_sessions_capped(client, monkeypatch):
    monkeypatch.setattr(web, "MAX_SESSIONS", 3)
    for i in range(5):
        web.SESSIONS.get(f"session-{i:04d}")
    assert len(web.SESSIONS._sessions) == 3
