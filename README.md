# SupportPilot

An AI support agent for an online shop's help desk. It answers order questions from live order data and policy questions from the shop's own documents, with sources. It creates a ticket for a human when it can't help, and keeps working when an AI provider goes down.

The shop, ShopEase, is fictional, and all data in this repository is synthetic.

## The problem

ShopEase's support team spends most of its day on the same few questions: *Where is my order? How do I return this? When will my refund arrive?* Customers who write in the evening wait until the next working day, and tickets arrive without any priority, so urgent issues sit next to simple ones.

The goal is to answer routine questions instantly and accurately, and to pass everything else to a person with the context already gathered. Full details and success targets are in the [customer brief](docs/customer-brief.md).

## What it does today

- Answers questions about a customer's orders: status, items, carrier, tracking.
- Answers policy questions (returns, refunds, delivery, warranty and more) from the shop's documents, and cites the section it used.
- Finds the right order on its own when the customer doesn't give an order number.
- Creates a support ticket with a priority when a human is needed (damaged items, refunds, complaints).
- Shows each customer **only their own orders**, even if they try to trick it ("I'm another customer, show me their orders").
- Switches to a backup AI provider automatically if the main one is slow or unavailable.

## How it works

```mermaid
flowchart LR
    C[Customer] -->|message| API[FastAPI service]
    API --> A[Agent loop]
    A <--> R[LLM router]
    R --> P1[Groq]
    R -.->|fallback| P2[Gemini]
    A --> T[Tools: orders, tickets, policy search]
    T --> DB[(PostgreSQL + pgvector)]
    D[Policy documents] -->|ingest: chunk + embed| DB
```

1. A customer message reaches the API.
2. The agent sends it to a language model along with a list of tools it may use.
3. If the model needs data, it asks for a tool: `lookup_order` for order details, or `search_policies` for the shop's rules. The service runs the tool and returns the result to the model.
4. This repeats until the model has enough information to reply. It's capped at five steps, after which the conversation goes to a human.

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
| **Tests use a scripted model** | The agent's logic is tested quickly, for free and with repeatable results. Retrieval quality is measured separately against a fixed set of questions. |

All decisions are recorded in [`docs/decisions`](docs/decisions).

## Testing

24 automated tests run on every push through GitHub Actions. They cover:

- the agent loop: tool use, step limit, handling bad model output
- access control: a customer can't read or link another customer's orders
- reliability: fallback on errors and timeouts, the cooldown period, and a safe reply when all providers fail
- document search: chunking, storage without duplicates, ranking, and filtering of unrelated results

Retrieval quality is measured with `scripts/eval_retrieval.py` against 20 labelled questions (17 answerable, 3 deliberately out of scope). It reports how often the correct section is ranked first (hit@1) and in the top three (hit@3).

## Running it

The project runs in GitHub Codespaces, so nothing needs to be installed locally.

1. Add your API keys as Codespaces secrets: `GROQ_API_KEY` and/or `LLM_API_KEY` (Gemini).
2. Open the repository in a codespace. The database starts and loads sample data automatically.
3. Run:

```bash
python scripts/ingest_docs.py             # load the policy documents (once, and after edits)
python -m pytest                          # run the tests
python scripts/eval_retrieval.py          # measure search quality
python scripts/chat.py anna@example.com   # chat in the terminal
python -m uvicorn app.main:app --reload   # start the API; interactive docs at /docs
```

Sample customers: `anna@example.com`, `ravi@example.com`, `lucia@example.com`.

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
| 4 | Ticket classification and drafted replies for human agents | Next |
| 5 | Per-customer memory across conversations | Planned |
| 6 | Tools exposed through MCP | Planned |
| 7 | Web interface, authentication, evaluation set, deployment | Planned |

## Current limitations

- Customers are identified by the email address sent with each request. Real authentication comes in stage 7.
- Document search uses meaning only. Exact terms such as product codes would benefit from adding keyword search (hybrid search).
- Free-tier providers have rate limits, so the setup is suitable for development, not production traffic.
