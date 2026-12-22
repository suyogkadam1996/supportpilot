"""Human review of the AI's draft replies, shared by the terminal tool and the web page.

WHY A SHARED FILE: the review rules (urgent first, what "approve" and "reject" change) must be the
same wherever a person reviews. Two copies of the same logic drift apart over time.
"""

from typing import Any, Literal

import psycopg

from app.triage import ensure_schema

PENDING_SQL = """
    SELECT t.id, t.subject, t.priority, t.category, t.sentiment, t.summary, t.draft_reply,
           t.draft_sources, t.triage_confidence, t.order_id, t.description, t.created_at, c.email
    FROM tickets t JOIN customers c ON c.id = t.customer_id
    WHERE t.review_status = 'pending' AND t.triaged_at IS NOT NULL
    ORDER BY CASE t.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END,
             t.created_at
"""


def list_pending(conn: psycopg.Connection) -> list[dict[str, Any]]:
    """Tickets with an AI draft waiting for a person, most urgent first."""
    ensure_schema(conn)
    return conn.execute(PENDING_SQL).fetchall()


def finish(
    conn: psycopg.Connection,
    ticket_id: int,
    decision: Literal["approved", "edited", "rejected"],
    final_reply: str | None,
) -> None:
    """Record a reviewer's decision. "Sending" is simulated: the final text is stored on the ticket.

    WHY keep "edited" separate from "approved": counting how often people change the AI's drafts
    is the simplest real-world measure of draft quality.
    """
    if decision not in ("approved", "edited", "rejected"):
        raise ValueError(f"Unknown decision: {decision}")
    status = "open" if decision == "rejected" else "in_progress"
    conn.execute(
        """UPDATE tickets SET review_status = %s, final_reply = %s, reviewed_at = now(), status = %s
           WHERE id = %s""",
        (decision, final_reply, status, ticket_id),
    )


def draft_stats(conn: psycopg.Connection) -> dict[str, int]:
    """How reviewers treated the drafts so far: the draft-quality numbers."""
    ensure_schema(conn)
    rows = conn.execute(
        "SELECT review_status, count(*) AS n FROM tickets WHERE triaged_at IS NOT NULL GROUP BY review_status"
    ).fetchall()
    return {r["review_status"]: r["n"] for r in rows}
