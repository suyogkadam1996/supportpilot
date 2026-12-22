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
from app.review import finish, list_pending  # noqa: E402

def main() -> None:
    with get_connection() as conn:
        tickets = list_pending(conn)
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
                finish(conn, t["id"], "approved", t["draft_reply"])
                print("Sent (simulated).\n")
            elif choice == "e":
                print("Type the reply. Finish with an empty line:")
                lines = iter(input, "")
                text = "\n".join(lines).strip()
                if text:
                    finish(conn, t["id"], "edited", text)
                    print("Edited reply sent (simulated).\n")
            elif choice == "r":
                finish(conn, t["id"], "rejected", None)
                print("Draft rejected. The ticket stays open for a manual reply.\n")
            else:
                print("Skipped.\n")


if __name__ == "__main__":
    main()
