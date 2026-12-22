"""Ticket triage: sort each ticket and draft a reply for the human team.

WHY THIS FILE EXISTS
The customer brief says tickets arrive with no category or priority, so urgent problems (double
charges, damaged goods) wait in the same queue as simple questions. When SupportPilot hands a
conversation to a human, it now also:

  - sorts it:      category, priority, customer mood (sentiment), one-line summary
  - drafts a reply the human can approve, edit or reject, based on the shop's policy text
  - says how sure it is (confidence), so reviewers know which drafts need a closer look

The draft is NEVER sent automatically. A person approves it first (scripts/review_tickets.py).
This is "human in the loop": the AI does the slow work, a person keeps the final say.
"""

import json
from pathlib import Path
from typing import Any, Literal

import psycopg
from pydantic import BaseModel, Field

from app import rag
from app.structured import ask_for_json

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "db" / "003_ticket_triage.sql"

Category = Literal[
    "order_status", "return_request", "refund", "damaged_or_wrong_item", "delivery_problem",
    "payment_issue", "warranty", "account_privacy", "other",
]
Priority = Literal["low", "normal", "high", "urgent"]
PRIORITY_RANK = {"low": 0, "normal": 1, "high": 2, "urgent": 3}


class TicketTriage(BaseModel):
    """The exact shape we require from the AI. Pydantic rejects anything else."""

    category: Category
    priority: Priority
    sentiment: Literal["positive", "neutral", "negative", "angry"]
    summary: str = Field(min_length=5, max_length=300)
    draft_reply: str = Field(min_length=10, max_length=2000)
    confidence: float = Field(ge=0, le=1)


# WHY a fallback: if the AI is down or keeps returning bad JSON, the ticket still gets saved with
# values that make a human look at it (confidence 0, a clear note), instead of being lost.
FALLBACK = TicketTriage(
    category="other",
    priority="normal",
    sentiment="neutral",
    summary="Automatic triage failed. Please read the conversation.",
    draft_reply="(No draft available. Automatic triage failed, please write the reply manually.)",
    confidence=0.0,
)

TRIAGE_PROMPT = """You sort customer support tickets for ShopEase, an online home and kitchen shop,
and draft a reply for a human colleague to review.

Return ONLY a JSON object with exactly these fields:
- "category": one of order_status, return_request, refund, damaged_or_wrong_item, delivery_problem,
  payment_issue, warranty, account_privacy, other
- "priority": one of low, normal, high, urgent
    urgent = money taken wrongly (double charge) or a safety issue
    high   = damaged, wrong or missing item; an angry customer
    normal = most requests; low = general questions
- "sentiment": one of positive, neutral, negative, angry
- "summary": one sentence for the support team
- "draft_reply": a friendly reply to the customer, signed "The ShopEase team". Use ONLY facts from the
  POLICY SECTIONS and ORDER DATA given. Never promise refunds, dates or amounts that are not in them.
  If information is missing, say a colleague will check and get back to them.
- "confidence": a number from 0 to 1 for how well the policy sections and data support the draft
"""


def ensure_schema(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))


def triage_ticket(
    conn: psycopg.Connection,
    llm_client: Any,
    embedder: rag.Embedder,
    ticket_id: int,
    conversation: str,
    evidence: list[dict[str, Any]] | None = None,
) -> TicketTriage:
    """Sort one ticket, draft a reply, and save both on the ticket."""
    ticket = conn.execute(
        "SELECT subject, description, priority, order_id FROM tickets WHERE id = %s", (ticket_id,)
    ).fetchone()

    # WHY search again: the chat agent may not have looked up a policy before handing off
    # (e.g. "my glass bowl arrived smashed"). The draft must be based on the shop's real rules.
    query = f"{ticket['subject']}. {ticket['description']}"
    policies = rag.search(conn, embedder, query, k=3)

    user_content = "\n\n".join([
        f"TICKET SUBJECT: {ticket['subject']}",
        f"TICKET DESCRIPTION: {ticket['description']}",
        f"CONVERSATION:\n{conversation}",
        "POLICY SECTIONS:\n" + (json.dumps(policies, indent=1) if policies else "(none found)"),
        "ORDER DATA AND OTHER TOOL RESULTS:\n" + (json.dumps(evidence, default=str) if evidence else "(none)"),
    ])
    result, _ok = ask_for_json(llm_client, TicketTriage, TRIAGE_PROMPT, user_content, FALLBACK)

    # WHY never lower the priority: if the chat agent already marked a double charge "urgent",
    # a second opinion must not quietly push it down the queue. Take the higher of the two.
    priority = max(result.priority, ticket["priority"], key=PRIORITY_RANK.__getitem__)

    conn.execute(
        """UPDATE tickets SET category = %s, priority = %s, sentiment = %s, summary = %s,
                  draft_reply = %s, draft_sources = %s, triage_confidence = %s, triaged_at = now()
           WHERE id = %s""",
        (result.category, priority, result.sentiment, result.summary, result.draft_reply,
         json.dumps([p["source"] for p in policies]), result.confidence, ticket_id),
    )
    return result.model_copy(update={"priority": priority})
