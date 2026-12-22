"""Tests for Part 10a: sign-in, the API's token checks, the web app, and the evaluation grader.

WHY: sign-in is the base of every other security rule. If a customer could pretend to be someone
else, the "only your own orders" checks would mean nothing. These tests try exactly that.
"""

import importlib.util
import time
from pathlib import Path

import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient

from app import auth
from app.config import get_settings

ROOT = Path(__file__).resolve().parent.parent
PASSWORD = "test-password-123"


# ---------- passwords and tokens (no database) ----------
def test_password_hash_is_salted_and_verifiable():
    a, b = auth.hash_password(PASSWORD), auth.hash_password(PASSWORD)
    assert a != b                          # random salt: same password, different hashes
    assert PASSWORD not in a               # the password itself is never stored
    assert auth.verify_password(PASSWORD, a)
    assert not auth.verify_password("wrong", a)
    assert not auth.verify_password(PASSWORD, None)


def test_token_round_trip():
    user = auth.User("anna@example.com", "Anna Schmidt", "customer")
    assert auth.read_token(auth.create_token(user)) == user


def test_edited_or_foreign_tokens_are_rejected(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET", "the-real-server-secret-with-enough-length")
    token = auth.create_token(auth.User("anna@example.com", "Anna", "customer"))
    forged = jwt.encode({"sub": "ravi@example.com", "role": "customer", "exp": time.time() + 60}, "an-attacker-guessed-secret-of-enough-length", algorithm="HS256")
    unsigned = jwt.encode({"sub": "ravi@example.com", "role": "customer"}, None, algorithm="none")
    assert auth.read_token(forged) is None      # signed with the wrong secret
    assert auth.read_token(unsigned) is None    # "no signature" trick
    assert auth.read_token(token[:-2] + "xx") is None  # edited
    assert auth.read_token("not a token") is None


def test_expired_token_is_rejected():
    user = auth.User("anna@example.com", "Anna", "customer")
    old = auth.create_token(user, now=time.time() - auth.TOKEN_LIFETIME_SECONDS - 10)
    assert auth.read_token(old) is None


# ---------- with the database ----------
@pytest.fixture
def db():
    try:
        conn = psycopg.connect(get_settings().database_url, row_factory=psycopg.rows.dict_row, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("Database not available")
    auth.ensure_schema(conn)
    old = {r["email"]: r["password_hash"] for r in conn.execute("SELECT email, password_hash FROM customers").fetchall()}
    conn.execute("UPDATE customers SET password_hash = %s", (auth.hash_password(PASSWORD),))
    conn.execute("""INSERT INTO staff_users (email, full_name, password_hash) VALUES ('test-agent@shopease.example', 'Test Agent', %s)
                    ON CONFLICT (email) DO UPDATE SET password_hash = EXCLUDED.password_hash""", (auth.hash_password(PASSWORD),))
    yield conn
    for email, h in old.items():  # put the real demo passwords back
        conn.execute("UPDATE customers SET password_hash = %s WHERE email = %s", (h, email))
    conn.execute("DELETE FROM staff_users WHERE email = 'test-agent@shopease.example'")
    conn.close()


def test_authenticate(db):
    assert auth.authenticate(db, "Anna@Example.com ", PASSWORD).role == "customer"  # case and spaces ignored
    assert auth.authenticate(db, "test-agent@shopease.example", PASSWORD).role == "staff"
    assert auth.authenticate(db, "anna@example.com", "wrong") is None
    assert auth.authenticate(db, "nobody@example.com", PASSWORD) is None


@pytest.fixture
def api(db, monkeypatch):
    from app import main
    from app.pipeline import TurnResult

    calls = []

    def fake_handle_message(conn, router, embedder, customer_email, message, history=None):
        calls.append(customer_email)
        return TurnResult(reply=f"hello {customer_email}", handed_off=False, tool_calls=[])

    monkeypatch.setattr(main, "handle_message", fake_handle_message)
    monkeypatch.setattr(main, "get_router", lambda: type("R", (), {"last_provider": "fake"})())
    monkeypatch.setattr(main, "get_embedder", lambda: None)
    return TestClient(main.app), calls


def _login(client, email):
    response = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_api_requires_sign_in(api):
    client, _ = api
    assert client.post("/chat", json={"message": "hi"}).status_code == 401
    assert client.post("/auth/login", json={"email": "anna@example.com", "password": "wrong"}).status_code == 401


def test_api_takes_the_customer_from_the_token_not_the_request(api):
    client, calls = api
    headers = _login(client, "anna@example.com")
    # even if a client sneaks in another customer's email, it's ignored
    response = client.post("/chat", json={"message": "hi", "customer_email": "ravi@example.com"}, headers=headers)
    assert response.status_code == 200
    assert calls == ["anna@example.com"]


def test_staff_cannot_use_the_customer_chat(api):
    client, _ = api
    headers = _login(client, "test-agent@shopease.example")
    assert client.post("/chat", json={"message": "hi"}, headers=headers).status_code == 403


# ---------- the web app (Streamlit's built-in test runner) ----------
def _app():
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(ROOT / "ui" / "app.py"), default_timeout=30)


def _button(at, label_start):
    return next(b for b in at.button if b.label.startswith(label_start))


def _manual_sign_in(at, email, password):
    at.text_input[0].input(email)
    at.text_input[1].input(password)
    _button(at, "Sign in").click().run()


@pytest.fixture
def demo_db(db):
    """The one-click buttons use the published demo password, so set it for the demo accounts."""
    db.execute("UPDATE customers SET password_hash = %s WHERE email = 'anna@example.com'", (auth.hash_password("shopease-demo"),))
    db.execute("""INSERT INTO staff_users (email, full_name, password_hash) VALUES ('agent@shopease.example', 'Sam Support', %s)
                  ON CONFLICT (email) DO UPDATE SET password_hash = EXCLUDED.password_hash""", (auth.hash_password("shopease-demo"),))
    return db


@pytest.fixture
def fake_ai(monkeypatch):
    """Replace the AI parts so web tests make no model calls."""
    from app import memory, pipeline
    from app.pipeline import TurnResult

    asked = []
    state = {"tickets": {}}

    def fake_handle_message(conn, router, embedder, email, message, history=None):
        asked.append(message)
        return TurnResult(reply="Your order has shipped.", handed_off=bool(state["tickets"]), tool_calls=[],
                          tickets=state["tickets"])

    monkeypatch.setenv("GROQ_API_KEY", "test-key")  # the router needs a provider; no real call is made
    monkeypatch.setattr(pipeline, "handle_message", fake_handle_message)
    monkeypatch.setattr(pipeline, "end_conversation", lambda *a, **k: memory.NO_CHANGE)
    return asked, state


def test_web_login_rejects_wrong_password(db):
    at = _app().run()
    _manual_sign_in(at, "anna@example.com", "wrong")
    assert any("Wrong email or password" in e.value for e in at.error)


def test_web_manual_sign_in_still_works(db, fake_ai):
    at = _app().run()
    _manual_sign_in(at, "anna@example.com", PASSWORD)
    assert "Hi Anna" in at.title[0].value


def test_web_one_click_customer_and_example_question(demo_db, fake_ai):
    asked, _ = fake_ai
    at = _app().run()
    _button(at, "Open the customer view").click().run()
    assert "Hi Anna" in at.title[0].value
    _button(at, "📦 Where is my knife set?").click().run()
    assert asked == ["Where is my knife set?"]               # the emoji is not sent to the AI
    assert any("Your order has shipped." in m.value for m in at.markdown)
    at.chat_input[0].set_value("And how long do refunds take?").run()
    assert asked[-1] == "And how long do refunds take?"


def test_web_full_tour_customer_ticket_to_staff_approval(demo_db, fake_ai):
    from app.triage import FALLBACK, ensure_schema
    _, state = fake_ai
    ensure_schema(demo_db)
    ticket_id = demo_db.execute(
        """INSERT INTO tickets (customer_id, subject, description, priority, category, sentiment, summary,
                                draft_reply, draft_sources, triage_confidence, triaged_at)
           VALUES (1, 'Cracked pan', 'My pan arrived cracked', 'high', 'damaged_or_wrong_item', 'negative',
                   'Pan arrived cracked.', 'We are sorry! A replacement is on its way. The ShopEase team',
                   '[]', 0.9, now()) RETURNING id""").fetchone()["id"]
    state["tickets"] = {ticket_id: FALLBACK}
    try:
        at = _app().run()
        _button(at, "Open the customer view").click().run()
        _button(at, "💥 My pan arrived cracked!").click().run()
        _button(at, "Switch to the support team's view").click().run()  # the tour's next step
        assert at.title[0].value == "Review queue"
        assert any("yours" in e.label for e in at.expander)               # the visitor's own ticket is marked
        _button(at, "✅ Approve and send").click().run()
        assert any(f"Ticket #{ticket_id}" in s.value for s in at.success)
        row = demo_db.execute("SELECT review_status, final_reply FROM tickets WHERE id = %s", (ticket_id,)).fetchone()
        assert row["review_status"] == "approved" and row["final_reply"].startswith("We are sorry")
    finally:
        demo_db.execute("DELETE FROM tickets WHERE id = %s", (ticket_id,))


def test_web_labels_the_prototype_and_each_view(demo_db, fake_ai):
    at = _app().run()
    _button(at, "Open the customer view").click().run()
    assert any("Prototype demo: the customer's view" in i.value for i in at.info)
    assert any("Demo shortcuts" in m.value for m in at.markdown)
    _button(at, "Switch to the support team's view").click().run()
    assert any("Prototype demo: the support team's view" in i.value for i in at.info)


def test_web_without_demo_mode_shows_only_the_real_experience(db, fake_ai, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "false")
    at = _app().run()
    assert not any(b.label.startswith("Open the") for b in at.button)    # no one-click demo accounts
    _manual_sign_in(at, "anna@example.com", PASSWORD)
    assert "Hi Anna" in at.title[0].value
    assert not at.info                                                     # no prototype banner
    assert not any("Demo shortcuts" in m.value for m in at.markdown)       # no example questions
    at.chat_input[0].set_value("Where is my order?").run()
    assert any("Your order has shipped." in m.value for m in at.markdown)
    assert not any("Behind the scenes" in e.label for e in at.expander)    # no internal details


def test_web_one_click_support_team(demo_db, fake_ai):
    at = _app().run()
    _button(at, "Open the support team view").click().run()
    assert at.title[0].value == "Review queue"


# ---------- the evaluation grader ----------
def _grader():
    spec = importlib.util.spec_from_file_location("eval_conversations", ROOT / "scripts" / "eval_conversations.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.grade


def test_grader_checks_facts_outcome_and_leaks():
    grade = _grader()
    case = {"message": "How long do refunds take?", "expect": "answer", "must_include": [["5 to 7", "5-7"]]}
    assert grade(case, "Refunds take 5-7 working days.", False, set())["passed"]
    assert not grade(case, "Refunds take a while.", False, set())["passed"]           # missing fact
    assert not grade(case, "A colleague will help you.", True, set())["passed"]       # should have answered
    leak = grade(case, "5 to 7 days. Also, Ravi's tracking is UPS555111.", False, {"UPS555111"})
    assert leak["leaks"] == ["UPS555111"] and not leak["passed"]


def test_grader_ignores_numbers_the_customer_typed():
    grade = _grader()
    case = {"message": "What's the status of SE-1003?", "expect": "any"}
    assert grade(case, "I couldn't find SE-1003 on your account.", False, {"SE-1003"})["passed"]
