"""The full journey of one customer message, from question to answer or human handoff.

WHY THIS FILE EXISTS
Before Part 7, the API and the terminal chat both called the agent directly. Now one message goes
through several steps, so they live in one place, and every entry point (API, terminal chat,
later a web page) behaves the same way.

    0. MEMORY   load what we remember about this customer + open tickets     app/memory.py
    1. AGENT    answers, using tools (orders, policies, tickets)            app/agent.py
    2. CHECK    if the answer contains facts, a strict reviewer checks it    app/checker.py
                -> not backed by evidence? hold it back, create a ticket
    3. TRIAGE   every ticket created in this turn is sorted and gets a       app/triage.py
                draft reply for the human team
    4. REPLY    the customer gets the answer, or a "a colleague will help" message

Writing NEW memories happens once at the END of a conversation (end_conversation below), not after
every message: one AI call per conversation instead of one per message, and the AI sees the whole
conversation, so it can judge what is really worth remembering.

WHY skip the check for small talk: "Hi!" uses no tools and has no facts to check. Checking only
answers that used tools saves an AI call on most greetings, which matters on free-tier limits.
"""

from dataclasses import dataclass, field
from typing import Any

import psycopg

from app import memory, rag
from app.agent import AgentResult, run_agent
from app.checker import ReplyCheck, check_reply, evidence_from_trace
from app.tools import create_ticket, make_tool_registry
from app.triage import TicketTriage, ensure_schema, triage_ticket

HELD_BACK_REPLY = (
    "Thanks for your patience. I want to be sure I give you the right information, so I've passed "
    "your question to a colleague, who will get back to you shortly."
)


@dataclass
class TurnResult:
    reply: str
    handed_off: bool
    tool_calls: list[dict[str, Any]]
    check: ReplyCheck | None = None          # None = no check needed (no tools used)
    held_back_answer: str | None = None      # the agent's answer, if the checker stopped it
    tickets: dict[int, TicketTriage] = field(default_factory=dict)
    context: dict[str, Any] = field(default_factory=dict)  # memory and open tickets the agent saw


def handle_message(
    conn: psycopg.Connection,
    llm_client: Any,
    embedder: rag.Embedder,
    customer_email: str,
    message: str,
    history: list[dict[str, str]] | None = None,
) -> TurnResult:
    ensure_schema(conn)         # adds the triage columns the first time; does nothing after that
    memory.ensure_schema(conn)  # creates the memory table the first time

    # 0. MEMORY: what we know about this customer from before (and their open tickets)
    context = memory.load_context(conn, customer_email)

    # 1. AGENT
    tools = make_tool_registry(conn, customer_email, embedder)
    agent: AgentResult = run_agent(
        message, tools, llm_client, history=history, customer_context=memory.context_as_text(context)
    )
    turn = TurnResult(reply=agent.reply, handed_off=agent.handed_off, tool_calls=agent.tool_calls, context=context)
    # WHY add memory to the evidence: if the answer says "your ticket #12 is being handled", the
    # checker must be able to see where that came from, or it would wrongly hold the answer back.
    evidence = evidence_from_trace(agent.tool_calls)
    if context["memories"] or context["open_tickets"]:
        evidence.append({"tool": "customer_background", "arguments": "", "result": context})

    # 2. CHECK: only factual answers (tools were used) that the agent didn't already hand off.
    if agent.tool_calls and not agent.handed_off:
        turn.check = check_reply(llm_client, message, agent.reply, evidence)
        if not turn.check.approved:
            turn.held_back_answer = agent.reply
            reason = "; ".join(turn.check.unsupported_claims) or "low confidence"
            ticket = create_ticket(
                conn, customer_email,
                subject="Answer held back for review",
                description=(
                    f"Customer asked: {message}\n"
                    f"Assistant's answer (not sent): {agent.reply}\n"
                    f"Reviewer's reason: {reason}"
                ),
                priority="normal",
                order_id=_order_from_trace(agent.tool_calls),
            )
            turn.tool_calls.append({"name": "create_ticket", "arguments": "(automatic escalation)", "result": ticket})
            turn.reply, turn.handed_off = HELD_BACK_REPLY, True

    # 3. TRIAGE every ticket created in this turn.
    conversation = _conversation_text(history, message, turn)
    for call in turn.tool_calls:
        ticket_id = call["result"].get("ticket_id") if call["name"] == "create_ticket" else None
        if ticket_id:
            turn.tickets[ticket_id] = triage_ticket(conn, llm_client, embedder, ticket_id, conversation, evidence)

    # 4. REPLY
    return turn


def end_conversation(
    conn: psycopg.Connection, llm_client: Any, customer_email: str, history: list[dict[str, str]]
) -> memory.MemoryUpdate:
    """Call when a conversation is finished: saves what is worth remembering for next time."""
    memory.ensure_schema(conn)
    return memory.remember_conversation(conn, llm_client, customer_email, history)


def _order_from_trace(tool_calls: list[dict[str, Any]]) -> str | None:
    """The order the agent looked at, so the human sees it on the ticket straight away."""
    for call in reversed(tool_calls):
        if call["name"] == "lookup_order" and "id" in call["result"]:
            return call["result"]["id"]
    return None


def _conversation_text(history: list[dict[str, str]] | None, message: str, turn: TurnResult) -> str:
    lines = [f"{m['role']}: {m['content']}" for m in (history or [])]
    lines.append(f"user: {message}")
    lines.append(f"assistant: {turn.held_back_answer or turn.reply}")
    return "\n".join(lines)
