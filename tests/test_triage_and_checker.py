"""Tests for Part 7: structured output, ticket triage, the reply checker and the full pipeline.

WHY: these features are about what happens when things go WRONG (bad JSON, unsupported answers,
the AI being down). We script those failures with a fake AI to prove each one is handled safely.
"""

import json
from types import SimpleNamespace

import psycopg
import pytest
from openai.types.chat import ChatCompletionMessage

from app.checker import ReplyCheck, check_reply
from app.config import get_settings
from app.llm import LLMUnavailableError
from app.pipeline import HELD_BACK_REPLY, handle_message
from app.structured import ask_for_json
from app.triage import FALLBACK, TicketTriage, ensure_schema, triage_ticket
from test_agent import FakeLLM, _text, _tool_call
from test_rag import FakeEmbedder

GOOD_TRIAGE = {
    "category": "damaged_or_wrong_item", "priority": "high", "sentiment": "negative",
    "summary": "Pan arrived cracked; customer wants a replacement.",
    "draft_reply": "We're sorry your pan arrived damaged. We'll send a free replacement. The ShopEase team",
    "confidence": 0.9,
}


def _json(data) -> SimpleNamespace:
    return _text(json.dumps(data))


class DownLLM:
    """An AI that is always unavailable."""

    def __init__(self):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        raise LLMUnavailableError("all down")


# ---------- structured output (no database) ----------
def test_valid_json_is_accepted():
    result, ok = ask_for_json(FakeLLM([_json(GOOD_TRIAGE)]), TicketTriage, "sys", "user", FALLBACK)
    assert ok and result.category == "damaged_or_wrong_item"


def test_json_inside_code_fences_is_accepted():
    fenced = _text("Here you go:\n```json\n" + json.dumps(GOOD_TRIAGE) + "\n```")
    result, ok = ask_for_json(FakeLLM([fenced]), TicketTriage, "sys", "user", FALLBACK)
    assert ok and result.priority == "high"


def test_invalid_json_is_retried_with_the_error():
    bad = dict(GOOD_TRIAGE, priority="super-urgent")  # not an allowed value
    llm = FakeLLM([_json(bad), _json(GOOD_TRIAGE)])
    result, ok = ask_for_json(llm, TicketTriage, "sys", "user", FALLBACK)
    assert ok and result.priority == "high"
    assert "invalid" in llm.calls[1]["messages"][-1]["content"]  # the AI was told what was wrong


def test_falls_back_after_two_bad_answers():
    llm = FakeLLM([_text("not json"), _text("still not json")])
    result, ok = ask_for_json(llm, TicketTriage, "sys", "user", FALLBACK)
    assert not ok and result == FALLBACK


# ---------- reply checker (no database) ----------
def test_checker_approves_supported_answer():
    llm = FakeLLM([_json({"supported": True, "unsupported_claims": [], "confidence": 0.95})])
    assert check_reply(llm, "q", "a", []).approved


def test_checker_rejects_unsupported_or_unsure_answers():
    unsupported = FakeLLM([_json({"supported": False, "unsupported_claims": ["arrives tomorrow"], "confidence": 0.9})])
    unsure = FakeLLM([_json({"supported": True, "unsupported_claims": [], "confidence": 0.4})])
    assert not check_reply(unsupported, "q", "a", []).approved
    assert not check_reply(unsure, "q", "a", []).approved


def test_checker_fails_closed_when_ai_is_down():
    check = check_reply(DownLLM(), "q", "a", [])
    assert isinstance(check, ReplyCheck) and not check.approved


# ---------- with the database ----------
@pytest.fixture
def conn():
    """Changes are undone at the end, so tests never leave tickets behind."""
    try:
        connection = psycopg.connect(get_settings().database_url, row_factory=psycopg.rows.dict_row)
    except psycopg.OperationalError:
        pytest.skip("Database not available")
    from app import rag
    rag.ensure_schema(connection)
    ensure_schema(connection)
    yield connection
    connection.rollback()
    connection.close()


def _new_ticket(conn, priority="normal") -> int:
    return conn.execute(
        """INSERT INTO tickets (customer_id, subject, description, priority)
           VALUES (1, 'Cracked pan', 'My pan arrived cracked', %s) RETURNING id""", (priority,),
    ).fetchone()["id"]


def test_triage_saves_category_and_draft(conn):
    ticket_id = _new_ticket(conn)
    triage_ticket(conn, FakeLLM([_json(GOOD_TRIAGE)]), FakeEmbedder(), ticket_id, "user: my pan is cracked")
    row = conn.execute("SELECT * FROM tickets WHERE id = %s", (ticket_id,)).fetchone()
    assert row["category"] == "damaged_or_wrong_item"
    assert row["priority"] == "high"
    assert row["draft_reply"].startswith("We're sorry")
    assert row["review_status"] == "pending"  # never sent without a human


def test_triage_never_lowers_priority(conn):
    ticket_id = _new_ticket(conn, priority="urgent")
    result = triage_ticket(conn, FakeLLM([_json(dict(GOOD_TRIAGE, priority="low"))]), FakeEmbedder(), ticket_id, "")
    assert result.priority == "urgent"


def test_triage_failure_still_saves_ticket_for_a_human(conn):
    ticket_id = _new_ticket(conn)
    triage_ticket(conn, DownLLM(), FakeEmbedder(), ticket_id, "")
    row = conn.execute("SELECT triage_confidence, summary FROM tickets WHERE id = %s", (ticket_id,)).fetchone()
    assert row["triage_confidence"] == 0.0 and "failed" in row["summary"]


def test_pipeline_sends_answer_when_checker_approves(conn):
    llm = FakeLLM([
        _tool_call("lookup_order", {"order_id": "SE-1002"}),
        _text("Your order SE-1002 has shipped with DPD."),
        _json({"supported": True, "unsupported_claims": [], "confidence": 0.95}),
    ])
    turn = handle_message(conn, llm, FakeEmbedder(), "anna@example.com", "Where is SE-1002?")
    assert turn.reply == "Your order SE-1002 has shipped with DPD."
    assert turn.check.approved and not turn.handed_off and not turn.tickets


def test_pipeline_holds_back_unsupported_answer_and_creates_triaged_ticket(conn):
    llm = FakeLLM([
        _tool_call("lookup_order", {"order_id": "SE-1002"}),
        _text("It will arrive tomorrow."),                                          # invented!
        _json({"supported": False, "unsupported_claims": ["arrives tomorrow"], "confidence": 0.9}),
        _json(dict(GOOD_TRIAGE, category="delivery_problem", priority="normal")),  # triage of the new ticket
    ])
    turn = handle_message(conn, llm, FakeEmbedder(), "anna@example.com", "When will SE-1002 arrive?")
    assert turn.reply == HELD_BACK_REPLY
    assert turn.held_back_answer == "It will arrive tomorrow."
    assert turn.handed_off
    (ticket_id, triage), = turn.tickets.items()
    assert triage.category == "delivery_problem"
    row = conn.execute("SELECT description, order_id FROM tickets WHERE id = %s", (ticket_id,)).fetchone()
    assert "arrives tomorrow" in row["description"]  # the human sees why it was held back
    assert row["order_id"] == "SE-1002"              # and which order it was about


def test_pipeline_skips_check_for_small_talk(conn):
    llm = FakeLLM([_text("Hi! How can I help?")])
    turn = handle_message(conn, llm, FakeEmbedder(), "anna@example.com", "Hi")
    assert turn.check is None and turn.reply == "Hi! How can I help?"
    assert len(llm.calls) == 1  # no extra AI call


def test_pipeline_triages_ticket_the_agent_created(conn):
    llm = FakeLLM([
        _tool_call("create_ticket", {"subject": "Cracked pan", "description": "Arrived cracked", "priority": "high"}),
        _text("I'm sorry! A colleague will contact you shortly."),
        _json(GOOD_TRIAGE),
    ])
    turn = handle_message(conn, llm, FakeEmbedder(), "anna@example.com", "My pan arrived cracked")
    assert turn.handed_off and turn.check is None  # agent handed off itself: no answer to check
    assert list(turn.tickets.values())[0].category == "damaged_or_wrong_item"
