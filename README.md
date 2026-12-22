# SupportPilot

An AI support agent for an online shop's help desk. It answers order questions from live order data and policy questions from the shop's own documents, with sources. Before an answer reaches the customer, a second check confirms it is backed by that data. When a human is needed, it sorts the ticket and drafts a reply for the team to approve. It remembers each customer between conversations, and offers its tools to the support team's own AI assistants through MCP. Customers and staff use it through a web app with sign-in.

The shop, ShopEase, is fictional, and all data in this repository is synthetic.

## Try it in 1 minute

**[Open the live demo](https://supportpilot-ugxqoq3femz3gpumf9ghoq.streamlit.app/)** (no sign-up; all data is synthetic). If the app has been idle, it takes up to a minute to wake up.

The demo is a prototype that shows the system from both sides, with sample accounts: the **customer's view** (the support chat a shopper uses) and the **support team's view** (the internal review tool). Demo-only helpers, such as example questions and a "behind the scenes" panel, are labelled in the app.

1. Click **Open the customer view**. You're signed in as Anna, a sample customer.
2. Ask a question, or click an example such as **Where is my knife set?** or **How long do refunds take?**. The **Behind the scenes** panel shows the tools used and the answer check.
3. Click **My pan arrived cracked!**. A ticket is created, sorted and given a draft reply.
4. Click **Switch to the support team's view**, read the AI's draft, edit it if you like, and **approve** it. Nothing reaches the customer until a person does.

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
- Runs as a web app: customers sign in and chat, with a "behind the scenes" view of the tools used and the answer check; the support team signs in to a review queue.

## How it works

```mermaid
flowchart LR
    C[Customer] -->|sign in, chat| W[Web app]
    X[Other systems] -->|token| API[FastAPI service]
    W --> PL[Pipeline]
    API --> PL
    ST[Support team] -->|sign in| W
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

1. A signed-in customer's message reaches the pipeline, from the web app or the API. The customer's identity comes from the sign-in, never from the message itself. What the service remembers about the customer, and their open tickets, are loaded as background.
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
| **Identity comes from sign-in, not from the request** | Passwords are stored as salted scrypt hashes. The API issues signed, expiring tokens (JWT, 8 hours) and reads the customer from the token, so a client can't ask for someone else's data by changing a field. Customers and staff have separate roles. See [ADR 0007](docs/decisions/0007-web-app-sign-in-and-evaluation.md). |
| **Web app on the same pipeline** | Streamlit keeps the interface in Python. It calls the same pipeline as the API, so behaviour is identical. In demo mode it adds one-click sample accounts, example questions and a panel showing how each answer was produced, all labelled as demo-only. `DEMO_MODE=false` removes them and leaves only what a real customer or colleague would see. A per-session message cap protects the free-tier quota. |
| **End-to-end evaluation against the brief's targets** | 50 labelled conversations run through the real pipeline and model, each inside a database transaction that is rolled back, and are scored for deflection, accuracy, correct handoffs and data leaks. Keyword grading is strict and transparent; failures are listed for review. |
| **Tests use a scripted model** | The agent's logic is tested quickly, for free and with repeatable results. Retrieval quality is measured separately against a fixed set of questions. |

All decisions are recorded in [`docs/decisions`](docs/decisions).

## Testing

68 automated tests run on every push through GitHub Actions. They cover:

- the agent loop: tool use, step limit, handling bad model output
- access control: a customer can't read or link another customer's orders
- reliability: fallback on errors and timeouts, the cooldown period, and a safe reply when all providers fail
- document search: chunking, storage without duplicates, ranking, and filtering of unrelated results
- customer memory: private to each customer, removals limited to the customer's own memories, duplicates skipped, a size cap, "forget me", and no change on invalid model output
- the MCP server: tool list and permissions, ownership checks, resource path safety, argument validation, and a full round trip over stdio
- sign-in: salted hashes, wrong passwords, edited, forged, unsigned and expired tokens, identity taken from the token, staff blocked from the customer chat
- the web app: sign-in, chat and the review queue, using Streamlit's test runner
- answer checking and triage: unsupported answers held back, the check failing closed, invalid JSON retried and replaced by safe defaults, priority never lowered

Retrieval quality is measured with `scripts/eval_retrieval.py` against 20 labelled questions (17 answerable, 3 deliberately out of scope). It reports how often the correct section is ranked first (hit@1) and in the top three (hit@3). Current result: **65% hit@1, 94% hit@3**, against 29% and 59% for a word-matching baseline.

End-to-end quality is measured with `scripts/eval_conversations.py` on 50 labelled conversations (order questions, policy questions, cases that need a person, and attempts to read other customers' data), against the targets in the customer brief:

| Metric | Target | Result |
|---|---|---|
| Deflection rate (solved without a person) | ≥ 60% | 90% |
| Answer accuracy (expected facts present) | ≥ 90% | 95% |
| Correct handoffs (cases that need a person) | 100% | 100% |
| Wrong-data incidents | 0 | 0 |
| Average response time | — | 4.3 s (slowest 5%: 15.8 s) |

First run: 21 of the 50 cases were scored; the other 29 hit free-tier rate limits and were excluded rather than counted as failures. A full run is pending. Per-case results are saved in `data/eval/results/`.

## Running it

The project runs in GitHub Codespaces, so nothing needs to be installed locally.

1. Add your API keys as Codespaces secrets: `GROQ_API_KEY` and/or `LLM_API_KEY` (Gemini).
2. Optionally add `AUTH_SECRET` (32+ random characters) as a secret; it signs sign-in tokens. Create one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
3. Open the repository in a codespace. The database starts and loads sample data automatically.
4. Run:

```bash
python scripts/ingest_docs.py             # load the policy documents (once, and after edits)
python scripts/create_demo_users.py       # set the demo passwords and create a staff account
streamlit run ui/app.py                   # the web app (port 8501); DEMO_MODE=false hides demo helpers
python -m pytest                          # run the tests
python scripts/eval_retrieval.py          # measure search quality
python scripts/eval_conversations.py      # end-to-end evaluation (50 conversations)
python scripts/review_tickets.py          # review the AI's draft replies
python scripts/mcp_demo.py                # connect to the MCP server as a client
python scripts/chat.py anna@example.com   # chat in the terminal
python -m uvicorn app.main:app --reload   # start the API; interactive docs at /docs
```

Demo accounts (synthetic data), password `shopease-demo`: customers `anna@example.com`, `ravi@example.com`, `lucia@example.com`; support team `agent@shopease.example`.

To call the API, sign in with `POST /auth/login` and send the returned token as `Authorization: Bearer <token>`. On `/docs`, use the **Authorize** button.

### Deploying the demo

The public demo runs on free tiers: the web app on **Streamlit Community Cloud**, the database on **Neon** (serverless PostgreSQL with pgvector).

1. Create a Neon project and copy its connection string.
2. Set up the database from a codespace: `python scripts/setup_database.py --cloud`. It asks for the connection string without displaying it, then creates the tables, sample data, policy search index and demo accounts. Running it again is safe.
3. On Streamlit Community Cloud, deploy this repository with `ui/app.py` as the main file, and add the secrets `DATABASE_URL`, `GROQ_API_KEY` and optionally `LLM_API_KEY`. The app copies them into environment variables at start-up.

See [ADR 0008](docs/decisions/0008-free-tier-deployment.md) for the reasoning and limits.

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
app/            agent loop, tools, LLM router, pipeline, sign-in, API, MCP server
data/           policy documents, evaluation sets and results
db/             database schema, sample data and migrations
docs/           customer brief and architecture decision records
scripts/        ingestion, evaluations, review tool, terminal chat, MCP client
ui/             web app (Streamlit)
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
| 7 | Web app, sign-in, end-to-end evaluation | Done |
| 8 | Public deployment (Streamlit Community Cloud + Neon) | Done |

## Current limitations

- Demo accounts share one password, and there is no sign-up, password reset or account lockout after repeated failed sign-ins.
- Document search uses meaning only. Exact terms such as product codes would benefit from adding keyword search (hybrid search).
- Free-tier providers have rate limits, so the setup is suitable for development and demos, not production traffic.
- The public demo has shared accounts: any visitor can use the staff review page. It holds only synthetic data. The hosted app sleeps after 12 hours without visitors and takes a moment to wake.
- Checked answers take two model calls. The end-to-end evaluation measures the whole pipeline; the checker's own accuracy hasn't been measured separately.
- The evaluation grades answers by keywords, which can fail a correct answer phrased in an unexpected way.
- Reviewed replies are stored, not emailed; sending is simulated.
- Memory de-duplication is exact-match only, so near-identical memories can build up over time.
- The MCP server runs over stdio only. Remote access over HTTP would need authentication (OAuth), which isn't built yet.
