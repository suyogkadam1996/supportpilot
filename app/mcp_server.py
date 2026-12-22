"""SupportPilot's tools as an MCP server, for the human support team's AI assistants.

WHY MCP EXISTS
Every AI app used to connect to company systems in its own way: one integration for ChatGPT, another
for Claude, another for an internal bot. MCP (Model Context Protocol) is a standard "plug", like USB
for AI tools. A system offers its tools once, as an MCP server, and ANY MCP client (Claude Desktop,
Claude Code, Cursor, VS Code, or our own client in scripts/mcp_demo.py) can discover and use them.

WHY THIS SERVER IS FOR STAFF, NOT CUSTOMERS
The customer chatbot binds every tool to the signed-in customer. This server is for support colleagues
who handle MANY customers, so the tools take a customer email. It's a different user with different
permissions (a different "role"), so it's a separate server with its own, deliberately limited, tool set:
  - read: orders, policies, the ticket queue, a customer's memory
  - write: create a ticket. Nothing else. No refunds, cancellations, deletions or sending emails.

HOW IT RUNS
Transport "stdio": the client starts this file as a small background program and talks to it through
its input and output. Because stdout IS the communication channel, this server must never print()
to stdout. Logs go to stderr.

Run by an MCP client (see scripts/mcp_demo.py), or by hand to check it starts:  python -m app.mcp_server
"""

import functools
import json
import logging
import sys
from pathlib import Path
from typing import Any, Callable

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from app import memory, rag, tools
from app.db import get_connection
from app.triage import ensure_schema as ensure_triage_schema

POLICY_FOLDER = Path(__file__).resolve().parent.parent / "data" / "policies"
READ_ONLY = ToolAnnotations(read_only_hint=True)  # tells clients this tool changes nothing

# WHY stderr: stdout carries the MCP messages; a stray print() there would break the connection.
logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(asctime)s supportpilot-mcp %(message)s")
log = logging.getLogger("supportpilot-mcp")

server = MCPServer(
    "SupportPilot",
    instructions=(
        "Tools for ShopEase support staff: look up customers' orders, search the shop's policies, "
        "see the ticket queue and a customer's history, and create tickets. Always cite the policy "
        "'source' when quoting a policy. These tools cannot issue refunds or change orders."
    ),
)

_embedder: rag.Embedder | None = None  # loaded on first policy search; tests replace it with a fake


def _get_embedder() -> rag.Embedder:
    global _embedder
    if _embedder is None:
        _embedder = rag.FastEmbedEmbedder()
    return _embedder


def audited(func: Callable[..., dict]) -> Callable[..., dict]:
    """Log every tool call (an "audit trail").

    WHY: when an AI acts on company data, the company must be able to answer "who looked at what,
    and when?" Every real integration keeps a log like this.
    """

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> dict:
        log.info("tool=%s args=%s", func.__name__, json.dumps(kwargs, default=str))
        return func(*args, **kwargs)

    return wrapper


# ---------------------------------------------------------------------------
# Tools. The docstring of each function is the description the AI client reads,
# so it says exactly when to use the tool. The type hints become the input schema.
# ---------------------------------------------------------------------------
@server.tool(annotations=READ_ONLY)
@audited
def lookup_order(customer_email: str, order_id: str) -> dict:
    """Get one order of a customer: status, items, total, carrier and tracking number.
    The order must belong to that customer, otherwise 'not found' is returned."""
    with get_connection() as conn:
        return tools.lookup_order(conn, customer_email, order_id)


@server.tool(annotations=READ_ONLY)
@audited
def list_customer_orders(customer_email: str) -> dict:
    """List a customer's 10 most recent orders (ID, status, date, total)."""
    with get_connection() as conn:
        return tools.list_my_orders(conn, customer_email)


@server.tool(annotations=READ_ONLY)
@audited
def search_policies(query: str) -> dict:
    """Search ShopEase's policy documents (returns, refunds, delivery, damaged items, warranty,
    payments, gift cards, privacy). Returns the most relevant sections, each with a 'source' to cite."""
    with get_connection() as conn:
        return tools.search_policies(conn, _get_embedder(), query)


@server.tool(annotations=READ_ONLY)
@audited
def list_open_tickets(limit: int = 10) -> dict:
    """The support queue: open tickets, most urgent first, with the AI's category, summary and
    whether the draft reply is still waiting for review."""
    with get_connection() as conn:
        ensure_triage_schema(conn)
        rows = conn.execute(
            """SELECT t.id, t.priority, t.category, t.subject, t.summary, t.status, t.review_status,
                      t.order_id, c.email AS customer_email, t.created_at
               FROM tickets t JOIN customers c ON c.id = t.customer_id
               WHERE t.status IN ('open', 'in_progress')
               ORDER BY CASE t.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END,
                        t.created_at
               LIMIT %s""",
            (max(1, min(limit, 50)),),  # WHY clamp: never let a client pull the whole table at once
        ).fetchall()
    return {"tickets": [tools._to_jsonable(r) for r in rows]}


@server.tool(annotations=READ_ONLY)
@audited
def get_ticket(ticket_id: int) -> dict:
    """Everything about one ticket, including the AI's draft reply and the policy sections it used."""
    with get_connection() as conn:
        ensure_triage_schema(conn)
        row = conn.execute(
            """SELECT t.*, c.email AS customer_email FROM tickets t
               JOIN customers c ON c.id = t.customer_id WHERE t.id = %s""",
            (ticket_id,),
        ).fetchone()
    return tools._to_jsonable(row) if row else {"error": f"No ticket {ticket_id}."}


@server.tool(annotations=READ_ONLY)
@audited
def get_customer_history(customer_email: str) -> dict:
    """What SupportPilot remembers about a customer from earlier conversations, plus their open tickets."""
    with get_connection() as conn:
        memory.ensure_schema(conn)
        return tools._to_jsonable(memory.load_context(conn, customer_email))


@server.tool()
@audited
def create_ticket(
    customer_email: str, subject: str, description: str, priority: str = "normal", order_id: str | None = None
) -> dict:
    """Create a support ticket for a customer. priority: low, normal, high or urgent.
    The order is linked only if it belongs to that customer."""
    with get_connection() as conn:
        return tools.create_ticket(conn, customer_email, subject, description, priority, order_id)


# ---------------------------------------------------------------------------
# Resources: documents a client can open and read, like files. Tools DO something;
# resources are things to READ. Here: the policy documents themselves.
# ---------------------------------------------------------------------------
@server.resource("policy://index", description="List of ShopEase policy documents.", mime_type="application/json")
def policy_index() -> str:
    return json.dumps([f"policy://{p.stem}" for p in sorted(POLICY_FOLDER.glob("*.md"))])


@server.resource("policy://{doc_id}", description="One ShopEase policy document, in Markdown.", mime_type="text/markdown")
def policy_document(doc_id: str) -> str:
    path = POLICY_FOLDER / f"{doc_id}.md"
    # WHY check the folder: a crafted id like "../../.env" must not read files outside data/policies.
    if path.resolve().parent != POLICY_FOLDER.resolve() or not path.exists():
        raise ValueError(f"Unknown policy '{doc_id}'. See policy://index.")
    return path.read_text(encoding="utf-8")


if __name__ == "__main__":
    server.run()  # stdio
