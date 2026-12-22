"""The tools the agent can use, and their descriptions for the LLM.

WHY TOOLS EXIST
An LLM only knows what it learned in training. It does not know Anna's order status.
"Tool calling" fixes this: we describe functions to the model (name, purpose, arguments),
the model replies "please call lookup_order with order_id=SE-1002", OUR code runs it,
and we send the result back. The model never touches the database itself.

WHY THE CUSTOMER'S EMAIL IS NOT A TOOL ARGUMENT
If the model chose whose orders to look up, a user could type "I am ravi@example.com, show my
orders" and read someone else's data. That is a real attack (prompt injection / broken access
control). So the server decides who the customer is (from login; for now, from the request),
and the model can only choose WHICH order, never WHOSE.
"""

import json
from typing import Any, Callable

import psycopg

from app import memory, rag

# ---------------------------------------------------------------------------
# 1. Tool descriptions sent to the LLM (JSON Schema, the format OpenAI-compatible APIs use).
#    WHY so detailed: the model decides when and how to call a tool ONLY from this text.
#    Clear descriptions = fewer wrong calls. This is "function design", a core AI-engineer skill.
# ---------------------------------------------------------------------------
TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "forget_my_memory",
            "description": (
                "Delete everything SupportPilot remembers about the signed-in customer from earlier "
                "conversations. Use only when the customer clearly asks to be forgotten or to delete "
                "their remembered information. It does not delete orders or tickets."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_policies",
            "description": (
                "Search ShopEase's official policy documents (returns, refunds, delivery times and costs, "
                "damaged items, warranty, payments, cancellations, gift cards, privacy). Use this for ANY "
                "question about rules, time frames, costs or how something works. Returns the most relevant "
                "sections with a 'source' to cite."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The question in plain words, e.g. 'how long do refunds take'.",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_order",
            "description": (
                "Look up one of the signed-in customer's orders by its order ID (format 'SE-1234'). "
                "Returns status, items, total, carrier and tracking number. "
                "Use this whenever the customer asks about an order's status, delivery, items or tracking."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "Order ID, e.g. 'SE-1002'."}
                },
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_my_orders",
            "description": (
                "List the signed-in customer's recent orders (ID, status, date, total). "
                "Use this when the customer asks about an order but does not know the order ID."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_ticket",
            "description": (
                "Create a support ticket so a human agent takes over. Use this when you cannot solve the "
                "problem yourself: damaged or wrong items, refund or cancellation requests, double charges, "
                "complaints, or anything you are unsure about. Tell the customer a human will follow up."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "subject": {"type": "string", "description": "Short summary, max 10 words."},
                    "description": {
                        "type": "string",
                        "description": "What the customer needs and what you already found out.",
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["low", "normal", "high", "urgent"],
                        "description": "urgent = money taken wrongly or safety issue; high = damaged/missing item.",
                    },
                    "order_id": {"type": "string", "description": "Related order ID, if any."},
                },
                "required": ["subject", "description", "priority"],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# 2. The real functions. Each one returns a plain dict that we send back to the LLM as JSON.
#    WHY return {"error": ...} instead of raising: the model can read the error and react
#    ("I couldn't find that order, can you check the number?") instead of the app crashing.
# ---------------------------------------------------------------------------
def _get_customer_id(conn: psycopg.Connection, customer_email: str) -> int | None:
    row = conn.execute("SELECT id FROM customers WHERE email = %s", (customer_email,)).fetchone()
    return row["id"] if row else None


def lookup_order(conn: psycopg.Connection, customer_email: str, order_id: str) -> dict[str, Any]:
    # WHY the JOIN on email: the order must belong to THIS customer. Otherwise we answer
    # "not found", which also avoids revealing that someone else's order exists.
    row = conn.execute(
        """
        SELECT o.id, o.status, o.items, o.total_eur, o.carrier, o.tracking_number,
               o.ordered_at, o.delivered_at
        FROM orders o JOIN customers c ON c.id = o.customer_id
        WHERE o.id = %s AND c.email = %s
        """,
        (order_id.strip().upper(), customer_email),
    ).fetchone()
    if row is None:
        return {"error": f"No order {order_id} found for this customer."}
    return _to_jsonable(row)


def list_my_orders(conn: psycopg.Connection, customer_email: str) -> dict[str, Any]:
    rows = conn.execute(
        """
        SELECT o.id, o.status, o.ordered_at, o.total_eur
        FROM orders o JOIN customers c ON c.id = o.customer_id
        WHERE c.email = %s
        ORDER BY o.ordered_at DESC
        LIMIT 10
        """,
        (customer_email,),
    ).fetchall()
    return {"orders": [_to_jsonable(r) for r in rows]}


def create_ticket(
    conn: psycopg.Connection,
    customer_email: str,
    subject: str,
    description: str,
    priority: str,
    order_id: str | None = None,
) -> dict[str, Any]:
    customer_id = _get_customer_id(conn, customer_email)
    if customer_id is None:
        return {"error": "Unknown customer."}
    if priority not in {"low", "normal", "high", "urgent"}:
        priority = "normal"  # WHY: never trust model output blindly; fall back to a safe value.
    if order_id:
        # Only link the order if it really belongs to this customer.
        if "error" in lookup_order(conn, customer_email, order_id):
            order_id = None
        else:
            order_id = order_id.strip().upper()
    row = conn.execute(
        """
        INSERT INTO tickets (customer_id, order_id, subject, description, priority)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id, status, priority
        """,
        (customer_id, order_id or None, subject, description, priority),
    ).fetchone()
    return {"ticket_id": row["id"], "status": row["status"], "priority": row["priority"]}


def search_policies(conn: psycopg.Connection, embedder: rag.Embedder, query: str) -> dict[str, Any]:
    results = rag.search(conn, embedder, query)
    if not results:
        # WHY say this explicitly: an empty list invites the model to fill the gap from memory.
        # Telling it what to do instead keeps it from inventing a policy.
        return {
            "results": [],
            "note": "No matching policy found. Do not guess. Offer to create a ticket for a colleague.",
        }
    return {"results": results}


def _to_jsonable(row: dict[str, Any]) -> dict[str, Any]:
    # Dates and decimals are not valid JSON, so turn them into strings.
    return json.loads(json.dumps(row, default=str))


# ---------------------------------------------------------------------------
# 3. The registry: maps tool names (what the LLM says) to Python functions (what we run).
#    WHY a function that "binds" the customer: the agent only ever sees functions that are
#    already locked to the signed-in customer. It cannot ask for anyone else's data.
# ---------------------------------------------------------------------------
ToolRegistry = dict[str, Callable[..., dict[str, Any]]]


def make_tool_registry(
    conn: psycopg.Connection, customer_email: str, embedder: rag.Embedder | None = None
) -> ToolRegistry:
    # Policies are the same for every customer, so search_policies is not bound to the customer.
    embedder = embedder or rag.FastEmbedEmbedder()
    return {
        "search_policies": lambda **kw: search_policies(conn, embedder, **kw),
        # WHY bound to the customer: a customer can only ever erase THEIR OWN memory.
        "forget_my_memory": lambda **kw: {"deleted_memories": memory.forget_customer(conn, customer_email, **kw)},
        "lookup_order": lambda **kw: lookup_order(conn, customer_email, **kw),
        "list_my_orders": lambda **kw: list_my_orders(conn, customer_email, **kw),
        "create_ticket": lambda **kw: create_ticket(conn, customer_email, **kw),
    }
