"""Chat with SupportPilot in the terminal.

WHY: the quickest way to try the agent while building. No browser, no JSON. It shows which tools
the agent called, what the answer checker decided, how tickets were sorted, and which AI provider
answered, so you can watch every step of the journey.

Run:  python scripts/chat.py anna@example.com
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # so "import app" works

from app.config import get_settings  # noqa: E402
from app.db import get_connection  # noqa: E402
from app.llm import LLMRouter, LLMUnavailableError  # noqa: E402
from app.pipeline import handle_message  # noqa: E402
from app.rag import FastEmbedEmbedder  # noqa: E402


def main() -> None:
    email = sys.argv[1] if len(sys.argv) > 1 else "anna@example.com"
    settings = get_settings()
    try:
        router = LLMRouter(settings.providers, timeout_seconds=settings.llm_timeout_seconds)
    except LLMUnavailableError as exc:
        sys.exit(str(exc))

    order = " -> ".join(f"{p.name} ({p.model})" for p in settings.providers)
    print(f"SupportPilot chatting as {email}")
    print(f"AI providers, in order: {order}")
    print("Type 'quit' to stop.\n")

    history: list[dict[str, str]] = []
    embedder = FastEmbedEmbedder()
    with get_connection() as conn:
        while True:
            user = input("You: ").strip()
            if user.lower() in {"quit", "exit"}:
                break
            if not user:
                continue
            print("   ...thinking")
            result = handle_message(conn, router, embedder, email, user, history=history)
            for call in result.tool_calls:
                print(f"   [tool] {call['name']}({call['arguments']}) -> {_short(call['result'])}")
            if result.check:
                verdict = "approved" if result.check.approved else "HELD BACK"
                print(f"   [checker] {verdict} (confidence {result.check.confidence:.2f})")
                if result.held_back_answer:
                    print(f"   [checker] unsupported: {result.check.unsupported_claims}")
                    print(f"   [checker] answer that was NOT sent: {result.held_back_answer}")
            for ticket_id, t in result.tickets.items():
                print(f"   [ticket #{ticket_id}] {t.category} | {t.priority} | {t.sentiment} | "
                      f"confidence {t.confidence:.2f}")
                print(f"   [ticket #{ticket_id}] summary: {t.summary}")
            print(f"   [answered by] {router.last_provider}")
            print(f"SupportPilot: {result.reply}\n")
            history += [{"role": "user", "content": user}, {"role": "assistant", "content": result.reply}]


def _short(value, limit: int = 200) -> str:
    text = str(value)
    return text if len(text) <= limit else text[:limit] + "..."


if __name__ == "__main__":
    main()
