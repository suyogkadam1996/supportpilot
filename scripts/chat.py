"""Chat with SupportPilot in the terminal.

WHY: the quickest way to try the agent while building. No browser, no JSON. It shows which tools
the agent called, so you can watch the loop working.

Run:  python scripts/chat.py anna@example.com
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # so "import app" works

from openai import OpenAI  # noqa: E402

from app.agent import run_agent  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import get_connection  # noqa: E402
from app.tools import make_tool_registry  # noqa: E402


def main() -> None:
    email = sys.argv[1] if len(sys.argv) > 1 else "anna@example.com"
    settings = get_settings()
    if not settings.llm_api_key:
        sys.exit("LLM_API_KEY is not set. See docs/steps/step-0-setup.md.")

    client = OpenAI(base_url=settings.llm_base_url, api_key=settings.llm_api_key)
    history: list[dict[str, str]] = []
    print(f"SupportPilot ({settings.llm_model}) chatting as {email}. Type 'quit' to stop.\n")

    with get_connection() as conn:
        tools = make_tool_registry(conn, email)
        while True:
            user = input("You: ").strip()
            if user.lower() in {"quit", "exit"}:
                break
            if not user:
                continue
            result = run_agent(user, tools, client, settings.llm_model, history)
            for call in result.tool_calls:
                print(f"   [tool] {call['name']}({call['arguments']}) -> {call['result']}")
            print(f"SupportPilot: {result.reply}\n")
            history += [{"role": "user", "content": user}, {"role": "assistant", "content": result.reply}]


if __name__ == "__main__":
    main()
