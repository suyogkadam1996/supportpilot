"""Tests for Part 9: the MCP server.

WHY two kinds of test:
  in-process  call the server's functions directly: fast, and we can swap in the fake embedder
  over stdio  start the server as a separate program and talk MCP to it, exactly like Claude Desktop
              would. This proves the real protocol works, including passing the database address.
"""

import asyncio
import json
import os
import sys
from pathlib import Path

import psycopg
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app import mcp_server
from app.config import get_settings
from test_rag import FakeEmbedder

ROOT = Path(__file__).resolve().parent.parent


def _json(result) -> dict:
    assert not result.is_error, result.content[0].text
    return json.loads(result.content[0].text)


def _needs_db():
    try:
        psycopg.connect(get_settings().database_url).close()
    except psycopg.OperationalError:
        pytest.skip("Database not available")


# ---------- no database needed ----------
def test_server_offers_the_expected_tools_with_correct_permissions():
    tools = {t.name: t for t in asyncio.run(mcp_server.server.list_tools())}
    assert set(tools) == {"lookup_order", "list_customer_orders", "search_policies", "list_open_tickets",
                          "get_ticket", "get_customer_history", "create_ticket"}
    assert tools["create_ticket"].annotations is None or not tools["create_ticket"].annotations.read_only_hint
    assert all(tools[n].annotations.read_only_hint for n in tools if n != "create_ticket")
    # no tool that moves money or deletes data
    assert not any(word in name for name in tools for word in ("refund", "cancel", "delete", "send"))


def test_policy_resources_can_be_read():
    index = asyncio.run(mcp_server.server.read_resource("policy://index"))
    assert "policy://returns" in json.loads(list(index)[0].content)
    doc = asyncio.run(mcp_server.server.read_resource("policy://returns"))
    assert "Return window" in list(doc)[0].content


def test_policy_resource_cannot_escape_the_policy_folder():
    with pytest.raises(Exception):
        asyncio.run(mcp_server.server.read_resource("policy://..%2F..%2F.env"))
    with pytest.raises(Exception):
        asyncio.run(mcp_server.server.read_resource("policy://does-not-exist"))


def test_bad_arguments_are_rejected_before_the_tool_runs():
    # Inside the server, invalid arguments raise a ToolError; the protocol layer turns it into an
    # error message for the client (checked in the stdio test below). The tool itself never runs.
    from mcp.server.mcpserver.exceptions import ToolError
    with pytest.raises(ToolError, match="valid integer"):
        asyncio.run(mcp_server.server.call_tool("get_ticket", {"ticket_id": "not-a-number"}))


# ---------- with the database ----------
def test_lookup_order_respects_customer_ownership():
    _needs_db()
    own = _json(asyncio.run(mcp_server.server.call_tool(
        "lookup_order", {"customer_email": "anna@example.com", "order_id": "SE-1002"})))
    assert own["carrier"] == "DPD"
    other = _json(asyncio.run(mcp_server.server.call_tool(
        "lookup_order", {"customer_email": "anna@example.com", "order_id": "SE-1003"})))
    assert "error" in other


def test_search_policies_over_mcp(monkeypatch):
    _needs_db()
    with psycopg.connect(get_settings().database_url) as conn:
        count = conn.execute("SELECT count(*) FROM doc_chunks").fetchone()[0] if conn.execute(
            "SELECT to_regclass('doc_chunks')").fetchone()[0] else 0
    if not count:
        pytest.skip("Policies not ingested")
    monkeypatch.setattr(mcp_server, "_embedder", FakeEmbedder())
    result = _json(asyncio.run(mcp_server.server.call_tool("search_policies", {"query": "gift card validity"})))
    assert "results" in result


def test_full_mcp_round_trip_over_stdio():
    """Start the server as its own program and talk real MCP to it."""
    _needs_db()
    params = StdioServerParameters(command=sys.executable, args=["-m", "app.mcp_server"],
                                   cwd=str(ROOT), env=dict(os.environ))

    async def run():
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                info = await session.initialize()
                names = {t.name for t in (await session.list_tools()).tools}
                orders = await session.call_tool("list_customer_orders", {"customer_email": "ravi@example.com"})
                bad = await session.call_tool("get_ticket", {"ticket_id": "not-a-number"})
                return info.server_info.name, names, _json(orders), bad

    name, names, orders, bad = asyncio.run(run())
    assert bad.is_error  # the client gets a clear error message; the server keeps running
    assert name == "SupportPilot"
    assert "lookup_order" in names
    assert {o["id"] for o in orders["orders"]} == {"SE-1003", "SE-1004"}
