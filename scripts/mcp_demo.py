"""An MCP client: connect to SupportPilot's MCP server the way any AI app would.

WHY THIS SCRIPT EXISTS
It shows both sides of MCP. The server (app/mcp_server.py) offers tools; this client starts it,
asks "what can you do?", and uses the answers. Claude Desktop, Claude Code or Cursor do the same
thing behind their settings screens.

Two modes:
  python scripts/mcp_demo.py
      Tour: lists the tools and documents the server offers, then calls a few of them.

  python scripts/mcp_demo.py --ask "Which open tickets are most urgent, and what does our policy say?"
      A GENERIC AI assistant that knows nothing about ShopEase. It discovers the tools over MCP at
      runtime, turns them into tool definitions for the AI, and runs a small agent loop. No ShopEase
      code is imported for the tools: that's the point of a standard protocol.
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# WHY pass env explicitly: an MCP client only gives the server a few basic settings (HOME, PATH...).
# Without this, the server wouldn't know the database address. Real clients have an "env" field
# in their config for the same reason.
SERVER = StdioServerParameters(command=sys.executable, args=["-m", "app.mcp_server"], cwd=str(ROOT), env=dict(os.environ))


def _text(result) -> str:
    return "\n".join(c.text for c in result.content if getattr(c, "text", None))


async def tour() -> None:
    async with stdio_client(SERVER) as (read, write):
        async with ClientSession(read, write) as session:
            info = await session.initialize()
            print(f"Connected to MCP server: {info.server_info.name}\n")

            print("TOOLS the server offers (discovered at runtime):")
            for tool in (await session.list_tools()).tools:
                kind = "read-only" if tool.annotations and tool.annotations.read_only_hint else "can change data"
                args = ", ".join(tool.input_schema.get("properties", {}))
                print(f"  - {tool.name}({args})  [{kind}]")

            print("\nRESOURCES (documents to read):")
            index = await session.read_resource("policy://index")
            print("  " + ", ".join(json.loads(index.contents[0].text)))

            print("\nCALL lookup_order(anna@example.com, SE-1002):")
            result = await session.call_tool("lookup_order", {"customer_email": "anna@example.com", "order_id": "SE-1002"})
            print("  " + _text(result).replace("\n", "\n  "))

            print("\nCALL list_open_tickets(limit=3):")
            result = await session.call_tool("list_open_tickets", {"limit": 3})
            print("  " + _text(result).replace("\n", "\n  "))

            print("\nREAD policy://gift-cards:")
            doc = await session.read_resource("policy://gift-cards")
            print("  " + doc.contents[0].text.replace("\n", "\n  "))


async def ask(question: str) -> None:
    from app.config import get_settings
    from app.llm import LLMRouter

    settings = get_settings()
    router = LLMRouter(settings.providers, timeout_seconds=settings.llm_timeout_seconds)

    async with stdio_client(SERVER) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            mcp_tools = (await session.list_tools()).tools
            # Translate MCP tool descriptions into the format the AI understands. This small
            # adapter is what every MCP-enabled AI app contains.
            ai_tools = [
                {"type": "function", "function": {"name": t.name, "description": t.description or "",
                                                  "parameters": t.input_schema}}
                for t in mcp_tools
            ]
            print(f"Discovered {len(ai_tools)} tools over MCP: {', '.join(t.name for t in mcp_tools)}\n")

            messages = [
                {"role": "system", "content": "You are an assistant for a customer support team. Use the "
                 "available tools to answer. Cite policy sources. Be concise."},
                {"role": "user", "content": question},
            ]
            for _ in range(6):
                response = router.chat.completions.create(messages=messages, tools=ai_tools, tool_choice="auto")
                message = response.choices[0].message
                if not message.tool_calls:
                    print(f"Assistant ({router.last_provider}): {message.content}")
                    return
                messages.append(message.model_dump(exclude_none=True))
                for call in message.tool_calls:
                    args = json.loads(call.function.arguments or "{}")
                    print(f"   [mcp tool] {call.function.name}({args})")
                    result = await session.call_tool(call.function.name, args)
                    messages.append({"role": "tool", "tool_call_id": call.id, "content": _text(result)})
            print("Stopped after 6 steps.")


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--ask":
        asyncio.run(ask(" ".join(sys.argv[2:])))
    else:
        asyncio.run(tour())
