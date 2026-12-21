# SupportPilot: agentic customer support platform

An AI support agent for **ShopEase**, a (fictional) online shop. It answers customers, looks up their
orders, creates tickets for a human when it can't help, and never shows one customer another's data.

> Portfolio project 1 of 17 (FDE / AI architect track). Built entirely on free tiers.
> Start with the [customer brief](docs/customer-brief.md) to see the problem it solves.

## Architecture (current: step 1)

```mermaid
flowchart LR
    C[Customer / chat widget] -->|POST /chat| API[FastAPI]
    API --> A[Agent loop<br/>app/agent.py]
    A <-->|tool calls| R[LLM router<br/>timeout, fallback, cooldown]
    R --> G1[Groq]
    R -.->|if Groq fails| G2[Gemini]
    A --> T[Tools<br/>bound to signed-in customer]
    T --> DB[(PostgreSQL + pgvector<br/>customers, orders, tickets)]
```

## Roadmap

| Step | What | Status |
|---|---|---|
| 0 | Setup: Codespaces, database, CI | ✅ |
| 1 | Hand-written agent loop + order and ticket tools | ✅ |
| 1b | Reliability: provider fallback, timeouts, circuit breaker | ✅ |
| 2 | RAG over policy documents, with citations | ⏳ |
| 3 | Ticket triage (structured JSON), drafted replies, confidence-based handoff | ⏳ |
| 4 | Per-customer memory across conversations | ⏳ |
| 5 | Tools exposed as an MCP server | ⏳ |
| 6 | UI, login, evaluation set (deflection rate), deployment | ⏳ |

## Run it

Everything runs in GitHub Codespaces. See [Step 0: setup](docs/steps/step-0-setup.md).

```bash
python -m pytest -v                         # run the tests
python scripts/chat.py anna@example.com     # chat in the terminal
python -m uvicorn app.main:app --reload     # start the API, then open /docs
```

Fake customers: `anna@example.com`, `ravi@example.com`, `lucia@example.com`.

## Key decisions

- [ADR 0001: free, cloud-based stack](docs/decisions/0001-free-cloud-stack.md)
- [ADR 0002: Groq first, Gemini as backup, automatic fallback](docs/decisions/0002-groq-first-with-fallback.md)

## Project layout

```
app/          agent loop, tools, API, settings
db/init.sql   tables and fake data (loaded automatically)
docs/         customer brief, decision records, step-by-step guides
scripts/      terminal chat
tests/        agent loop tests (fake LLM) and tool tests (real database)
.devcontainer Codespaces setup (Python + Postgres)
.github/      CI: runs all tests on every push
```
