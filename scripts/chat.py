"""Chat with SupportPilot in the terminal.

WHY: the quickest way to try the agent while building. No browser, no JSON. It shows which tools
the agent called and which AI provider answered, so you can watch everything working.

Run:  python scripts/chat.py anna@example.com
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # so "import app" works

from app.agent import run_agent  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import get_connection  # noqa: E402
from app.llm import LLMRouter, LLMUnavailableError  # noqa: E402
from app.tools import make_tool_registry  # noqa: E402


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
    with get_connection() as conn:
        tools = make_tool_registry(conn, email)
        while True:
            user = input("You: ").strip()
            if user.lower() in {"quit", "exit"}:
                break
            if not user:
                continue
            print("   ...thinking")
            result = run_agent(user, tools, router, history=history)
            for call in result.tool_calls:
                print(f"   [tool] {call['name']}({call['arguments']}) -> {call['result']}")
            print(f"   [answered by] {router.last_provider}")
            print(f"SupportPilot: {result.reply}\n")
            history += [{"role": "user", "content": user}, {"role": "assistant", "content": result.reply}]


if __name__ == "__main__":
    main()
