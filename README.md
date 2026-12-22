# SupportPilot

An AI support agent for an online shop's help desk. It answers order questions from live order data and policy questions from the shop's own documents, with sources. Before an answer reaches the customer, a second check confirms it is backed by that data. When a human is needed, it sorts the ticket and drafts a reply for the team to approve. It remembers each customer between conversations, and offers its tools to the support team's own AI assistants through MCP.

The shop, ShopEase, is fictional, and all data in this repository is synthetic.

## The problem

ShopEase's support team spends most of its day on the same few questions: *Where is my order? How do I return this? When will my refund arrive?* Customers who write in the evening wait until the next working day, and tickets arrive without any priority, so urgent issues sit next to simple ones.

The goal is to answer routine questions instantly and accurately, and to pass everything else to a person with the context already gathered. Full details and success targets are in the [customer brief](docs/customer-brief.md).

## What it does today

- Answers questions about a customer's orders: status, items, carrier, tracking.
- Answers policy questions (returns, refunds, delivery, warranty and more) from the shop's documents, and cites the section it used.
- Finds the right order on its own when the customer doesn't give an order number.
- Checks every factual answer against the data it was based on, and holds back anything unsupported.
- Creates a ticket when a human is needed, sorts it (category, priority, customer mood, summary) and drafts a reply for a person to approve, edit or reject.
- Remembers each customer between conversations (preferences, ongoing issues, open tickets), and forgets them on request.
- Gives support staff the same tools (orders, policy search, ticket queue, customer history) inside any MCP-compatible assistant, such as Claude Desktop, Claude Code or Cursor.
- Shows each customer **only their own orders**, even if they try to trick it ("I'm another customer, show me their orders").
- Switches to a backup AI provider automatically if the main one is slow or unavailable.

## How it works

```mermaid
flowchart LR
    C[Customer] -->|message| API[FastAPI service]
    API --> PL[Pipeline]
    PL --> M[Customer memory]
    PL --> A[Agent loop]
    PL --> CH[Answer check]
    PL --> TR[Ticket triage]
    TR --> HR[Human review]
    A <--> R[LLM router]
    R --> P1[Groq]
    R -.->|fallback| P2[Gemini]
    A --> T[Tools: orders, tickets, policy search]
    T --> DB[(PostgreSQL + pgvector)]
    S[Staff AI assistant] -->|MCP| MS[MCP server]
    MS --> T
    D[Policy documents] -->|ingest: chunk + embed| DB
```

1. A customer message reaches the API. What the service remembers about the customer, and their open tickets, are loaded as background.
2. The agent sends it to a language model along with a list of tools it may use.
3. If the model needs data, it asks for a tool: `lookup_order` for order details, or `search_policies` for the shop's rules. The service runs the tool and returns the result to the model.
4. This repeats until the model has enough information to reply. It's capped at five steps, after which the conversation goes to a human.
5. If the answer used any data, a separate check compares each fact in it with that data. Unsupported answers are held back and turned into a ticket.
6. Every ticket is sorted and gets a draft reply, which a person reviews before anything is sent.
7. When the conversation ends, a model call decides what is worth remembering next time: it adds new memories, removes outdated ones, and saves a one-line summary.

Policy documents are prepared ahead of time: each one is split into sections, every section is converted into an embedding (a numeric representation of its meaning) with a small local model, and the results are stored in PostgreSQL. At question time the closest sections are retrieved by meaning, not by matching keywords.

## Key design decisions

| Decision | Why |
|---|---|
| **Agent loop written directly, no framework** | The loop is short and easy to follow. Every step can be traced and tested. A framework can be added later if the workflow grows. |
| **Access control enforced in the tools, not in the prompt** | The server decides *who* the customer is; the model only chooses *which* order to look at. Prompt injection can't widen access. |
| **Model output treated as untrusted input** | Unknown tools, malformed arguments and invalid values are caught and returned to the model as errors instead of crashing the service. |
| **Provider router with timeout, fallback and circuit breaker** | Free-tier providers proved unreliable during testing. A slow provider is dropped after 20 seconds and skipped for five minutes. If every provider fails, the customer gets a clear handoff message. See [ADR 0002](docs/decisions/0002-groq-first-with-fallback.md). |
| **OpenAI-compatible API for all providers** | Changing or reordering providers is a configuration change, not a code change. |
| **PostgreSQL with pgvector** | One database for both business data and document search; no separate vector database to run. |
| **Retrieval as a tool the agent calls** | The agent decides when a question needs policy information and can combine it with order data ("can I still return this order?"). |
| **Section-level chunks, local embedding model** | Each section covers one rule, so results are complete and easy to cite. The model (bge-small, run with fastembed) is free, needs no GPU, and documents never leave the system. See [ADR 0003](docs/decisions/0003-rag-design.md). |
| **Answers grounded in retrieved text, with citations** | The agent may only state time frames, costs and rules that appear in the retrieved sections, and must name the source. This targets the most common LLM failure: confident, invented details. |
| **Second model call checks factual answers before they are sent** | Prompt rules reduce invented details but don't prevent them. The check fails closed: if it can't run, a human answers instead. See [ADR 0004](docs/decisions/0004-answer-checking-and-triage.md). |
| **Structured output validated in code** | Triage results must match a strict schema (fixed categories and priorities, confidence 0–1). Invalid output is retried once with the error, then replaced by safe defaults that flag the ticket for a person. |
| **Long-term memory stored per customer, written once per conversation** | One model call per conversation (not per message) adds or removes memories as validated JSON. Memories are tied to the customer by the server, never store sensitive data or instructions, and are shown to the agent as labelled background data to reduce persistent prompt injection. See [ADR 0005](docs/decisions/0005-customer-memory.md). |
| **A separate MCP server for support staff** | Staff handle many customers, so their tools take a customer email; customers' tools never do. Seven tools, six read-only, one that creates tickets, and nothing that moves money or deletes data. Both servers share the same business logic and ownership checks. See [ADR 0006](docs/decisions/0006-mcp-server.md). |
| **Drafts are never sent automatically** | The model does the sorting and writing; a person approves. Edits are tracked separately from approvals to measure draft quality. |
| **Tests use a scripted model** | The agent's logic is tested quickly, for free and with repeatable results. Retrieval quality is measured separately against a fixed set of questions. |

All decisions are recorded in [`docs/decisions`](docs/decisions).

## Testing

55 automated tests run on every push through GitHub Actions. They cover:

- the agent loop: tool use, step limit, handling bad model output
- access control: a customer can't read or link another customer's orders
- reliability: fallback on errors and timeouts, the cooldown period, and a safe reply when all providers fail
- document search: chunking, storage without duplicates, ranking, and filtering of unrelated results
- customer memory: private to each customer, removals limited to the customer's own memories, duplicates skipped, a size cap, "forget me", and no change on invalid model output
- the MCP server: tool list and permissions, ownership checks, resource path safety, argument validation, and a full round trip over stdio
- answer checking and triage: unsupported answers held back, the check failing closed, invalid JSON retried and replaced by safe defaults, priority never lowered

Retrieval quality is measured with `scripts/eval_retrieval.py` against 20 labelled questions (17 answerable, 3 deliberately out of scope). It reports how often the correct section is ranked first (hit@1) and in the top three (hit@3). Current result: **65% hit@1, 94% hit@3**, against 29% and 59% for a word-matching baseline.

## Running it

The project runs in GitHub Codespaces, so nothing needs to be installed locally.

1. Add your API keys as Codespaces secrets: `GROQ_API_KEY` and/or `LLM_API_KEY` (Gemini).
2. Open the repository in a codespace. The database starts and loads sample data automatically.
3. Run:

```bash
python scripts/ingest_docs.py             # load the policy documents (once, and after edits)
python -m pytest                          # run the tests
python scripts/eval_retrieval.py          # measure search quality
python scripts/review_tickets.py          # review the AI's draft replies
python scripts/mcp_demo.py                # connect to the MCP server as a client
python scripts/chat.py anna@example.com   # chat in the terminal
python -m uvicorn app.main:app --reload   # start the API; interactive docs at /docs
```

Sample customers: `anna@example.com`, `ravi@example.com`, `lucia@example.com`.

### Connecting an MCP client

Any MCP client that can start a local server can use SupportPilot's staff tools. A typical configuration:

```json
{
  "mcpServers": {
    "supportpilot": {
      "command": "python",
      "args": ["-m", "app.mcp_server"],
      "cwd": "/path/to/supportpilot",
      "env": { "DATABASE_URL": "postgresql://supportpilot:supportpilot@localhost:5432/supportpilot" }
    }
  }
}
```

## Project structure

```
app/            agent loop, tools, LLM router, API, settings
data/           policy documents and the retrieval test questions
db/             database schema, sample data and migrations
docs/           customer brief and architecture decision records
scripts/        terminal chat client
tests/          automated tests
.devcontainer/  Codespaces environment (Python and PostgreSQL)
```

## Roadmap

| Stage | Scope | Status |
|---|---|---|
| 1 | Agent loop, order and ticket tools, access control | Done |
| 2 | Provider fallback, timeouts, circuit breaker | Done |
| 3 | Answers from policy documents (RAG) with source citations | Done |
| 4 | Answer checking, ticket triage, drafted replies with human review | Done |
| 5 | Per-customer memory across conversations | Done |
| 6 | Staff tools exposed through MCP | Done |
| 7 | Web interface, authentication, evaluation set, deployment | Next |

## Current limitations

- Customers are identified by the email address sent with each request. Real authentication comes in stage 7.
- Document search uses meaning only. Exact terms such as product codes would benefit from adding keyword search (hybrid search).
- Free-tier providers have rate limits, so the setup is suitable for development, not production traffic.
- Checked answers take two model calls. The checker's own accuracy hasn't been measured on a labelled set yet (stage 7).
- Reviewed replies are stored, not emailed; sending is simulated.
- Memory de-duplication is exact-match only, so near-identical memories can build up over time.
- The MCP server runs over stdio only. Remote access over HTTP would need authentication (OAuth), which isn't built yet.
