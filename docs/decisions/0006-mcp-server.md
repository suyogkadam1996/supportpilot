# ADR 0006: Offer SupportPilot's tools to the support team through MCP

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

Support staff increasingly work inside AI assistants (Claude Desktop, Claude Code, Cursor, IDE copilots). Building a
separate integration for each one doesn't scale. The Model Context Protocol (MCP) is an open standard: a system
exposes its tools once as an MCP server, and any MCP client can discover and call them.

## Decision

1. **A separate MCP server for staff** (`app/mcp_server.py`), built with the official MCP Python SDK (v2, `MCPServer`).
   The customer chatbot binds every tool to the signed-in customer; staff handle many customers, so these tools
   take a customer email. A different role gets a different server with its own tool set, rather than one
   server with mixed permissions.
2. **Least privilege:** seven tools, six read-only (orders, policy search, ticket queue, one ticket, customer
   history) and one write (`create_ticket`). No refunds, cancellations, deletions or outgoing messages. Read-only
   tools carry the MCP `read_only_hint` annotation, so clients can skip confirmation prompts for them.
3. **Shared business logic:** MCP tools call the same functions the chatbot uses (`app/tools.py`, `app/memory.py`).
   Ownership checks (an order must belong to the given customer) apply in both.
4. **Resources** for reading: `policy://index` and `policy://{doc_id}` serve the policy documents. Ids are checked so
   a crafted id can't read files outside `data/policies`.
5. **Transport: stdio.** The client starts the server as a local process. Logs go to stderr, because stdout carries
   the protocol.
6. **Audit trail:** every tool call is logged with its arguments.
7. **A reference client** (`scripts/mcp_demo.py`) shows discovery and use. Its `--ask` mode is a generic agent with no
   ShopEase code for tools: it discovers them over MCP and converts them to function definitions for the model.

## Consequences

**Good**
- Any MCP-compatible assistant can use the support tools without custom integration work.
- One implementation of the business rules serves both the customer chatbot and staff tools.
- Tests cover the tool list and permissions, path safety for resources, argument validation, and a full round trip
  over stdio.

**Trade-offs**
- stdio means the server runs where the client runs, with that machine's database access. Remote access over
  streamable HTTP would need authentication (OAuth) and per-user authorisation, which isn't built yet.
- Without login, the server trusts whoever starts it. Acceptable for a local staff tool; not for remote access.
- The audit log goes to stderr only. A production system would store it centrally and keep it.
