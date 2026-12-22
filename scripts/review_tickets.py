"""Review the AI's draft replies: approve, edit or reject them (the human in the loop).

WHY THIS SCRIPT EXISTS
The AI sorts tickets and drafts replies, but a person decides what is sent. Tickets are shown most
urgent first, with the AI's summary, its confidence and the policy sections the draft is based on.
In a real company this would be a screen in the help-desk tool (Zendesk, Freshdesk...); the logic
is the same. "Sending" is simulated: the approved text is saved as final_reply.

Run:  python scripts/review_tickets.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import get_connection  # noqa: E402
from app.triage import ensure_schema  # noqa: E402

PENDING = """
    SELECT t.id, t.subject, t.priority, t.category, t.sentiment, t.summary, t.draft_reply,
           t.draft_sources, t.triage_confidence, t.order_id, c.email
    FROM tickets t JOIN customers c ON c.id = t.customer_id
    WHERE t.review_status = 'pending' AND t.triaged_at IS NOT NULL
    ORDER BY CASE t.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END,
             t.created_at
"""


def main() -> None:
    with get_connection() as conn:
        ensure_schema(conn)
        tickets = conn.execute(PENDING).fetchall()
        if not tickets:
            print("No tickets waiting for review.")
            return
        print(f"{len(tickets)} ticket(s) waiting for review, most urgent first.\n")

        for t in tickets:
            confidence = t["triage_confidence"] or 0
            print("=" * 70)
            print(f"Ticket #{t['id']}  |  {t['priority'].upper()}  |  {t['category']}  |  customer mood: {t['sentiment']}")
            print(f"From: {t['email']}   Order: {t['order_id'] or '-'}")
            print(f"Summary: {t['summary']}")
            # WHY show confidence: reviewers can approve confident drafts quickly and read
            # low-confidence ones carefully. That is where the time savings come from.
            flag = "  <- read carefully" if confidence < 0.7 else ""
            print(f"AI confidence: {confidence:.2f}{flag}")
            print(f"Based on: {', '.join(t['draft_sources'] or []) or 'no policy sections'}")
            print("-" * 70)
            print(t["draft_reply"])
            print("-" * 70)

            choice = input("[a]pprove and send / [e]dit / [r]eject / [s]kip / [q]uit: ").strip().lower()
            if choice == "q":
                break
            if choice == "a":
                _finish(conn, t["id"], "approved", t["draft_reply"])
                print("Sent (simulated).\n")
            elif choice == "e":
                print("Type the reply. Finish with an empty line:")
                lines = iter(input, "")
                text = "\n".join(lines).strip()
                if text:
                    _finish(conn, t["id"], "edited", text)
                    print("Edited reply sent (simulated).\n")
            elif choice == "r":
                _finish(conn, t["id"], "rejected", None)
                print("Draft rejected. The ticket stays open for a manual reply.\n")
            else:
                print("Skipped.\n")


def _finish(conn, ticket_id: int, review_status: str, final_reply: str | None) -> None:
    # WHY keep "edited" separate from "approved": counting how often people change the AI's drafts
    # is the simplest real-world measure of draft quality.
    status = "open" if review_status == "rejected" else "in_progress"
    conn.execute(
        """UPDATE tickets SET review_status = %s, final_reply = %s, reviewed_at = now(), status = %s
           WHERE id = %s""",
        (review_status, final_reply, status, ticket_id),
    )


if __name__ == "__main__":
    main()
