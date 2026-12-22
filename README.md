# SupportPilot

An AI support agent for an online shop. It answers customers from live order data and the shop's own policies, checks every answer before it's sent, and hands anything it can't resolve to a person, with a sorted ticket and a draft reply that a human approves.

Built for **ShopEase**, a fictional home and kitchen shop. All data is synthetic.

## Try it in 1 minute

**[Open the live demo](https://supportpilot-ugxqoq3femz3gpumf9ghoq.streamlit.app/)**: no sign-up. If the app has been idle, it takes up to a minute to wake up.

1. Click **Sign in as Anna** (a sample customer).
2. Click an example such as **Where is my knife set?**, then open **Behind the scenes** to see the tools used and the answer check.
3. Click **My pan arrived cracked!**. A ticket is created, sorted and given a draft reply.
4. **Sign out**, click **Sign in as Sam** (the support team), and approve the draft. Nothing reaches the customer until a person does.

## What it does

- **Answers order questions** by looking up the customer's orders itself, including finding the right order when no number is given.
- **Answers policy questions** (returns, refunds, delivery, warranty…) from the shop's documents, and cites the section used.
- **Checks every factual answer** against the data it came from, and holds back anything unsupported.
- **Hands off to a person** when needed: the ticket is sorted by category, urgency and customer mood, with a draft reply for review.
- **Remembers each customer** between conversations, and forgets them on request.
- **Keeps working when an AI provider fails**, by switching to a backup automatically.
- **Offers its tools to staff AI assistants** (Claude Desktop, Cursor and others) through MCP.

## How it works

```mermaid
flowchart TB
    C([Customer]) --> W[Web app]
    S([Support team]) --> W
    O([Other systems]) --> API[REST API]
    X([Staff AI assistant]) --> MCP[MCP server<br/>staff tools]

    W --> P
    API --> P

    subgraph P[Message pipeline]
        direction LR
        M[1 · Customer<br/>memory] --> A[2 · Agent loop<br/>with tools] --> CH[3 · Answer<br/>check] --> TR[4 · Ticket triage<br/>+ draft reply]
    end

    P <--> R[LLM router<br/>timeouts · fallback]
    R --> G[Groq]
    R -.->|backup| GM[Gemini]

    P --> DB[(PostgreSQL + pgvector<br/>orders · tickets<br/>memories · policy index)]
    MCP --> DB
    W -.->|review queue| DB
```

1. A signed-in customer's message reaches the pipeline, from the web app or the API. Their identity comes from the sign-in, never from the message.
2. The **agent** calls tools to look up orders or search the policies, and repeats until it can answer (at most five steps).
3. A separate **answer check** compares every fact in the reply with the data the agent received. Unsupported answers are held back.
4. Anything that needs a person becomes a **ticket**: sorted, with a draft reply grounded in the policies. A person approves, edits or rejects it.
5. When the chat ends, the service saves what is worth **remembering** about the customer.

More detail, including a step-by-step diagram of one message, is in [docs/architecture.md](docs/architecture.md).

## Results

Measured against the targets in the [customer brief](docs/customer-brief.md):

| Metric | Target | Result |
|---|---|---|
| Conversations solved without a person | ≥ 60% | **90%** |
| Answer accuracy | ≥ 90% | **95%** |
| Cases needing a person that reached one | 100% | **100%** |
| Answers showing another customer's data | 0 | **0** |
| Policy search: right section in the top 3 | — | **94%** (word-matching baseline: 59%) |

The end-to-end figures come from a labelled set of 50 conversations; in the first run, 21 were scored and the rest hit free-tier rate limits. **77 automated tests** run on every push.

## Key design decisions

- **Access control lives in the tools, not the prompt.** The server decides *whose* data a tool can read, so prompt injection can't widen access.
- **A second model checks facts before anything is sent,** and the check fails closed: if it can't run, a person answers. ([ADR 0004](docs/decisions/0004-answer-checking-and-triage.md))
- **People approve every drafted reply.** The AI sorts and writes; it never sends on its own.
- **Provider-independent model access,** with timeouts, fallback and a circuit breaker, after the free tier proved unreliable. ([ADR 0002](docs/decisions/0002-groq-first-with-fallback.md))
- **One PostgreSQL database for data and search** (pgvector), with a small local embedding model, so documents never leave the system. ([ADR 0003](docs/decisions/0003-rag-design.md))
- **The agent loop is written directly,** without a framework, so every step is visible and testable.

All eight decision records, with their trade-offs, are in [docs/decisions](docs/decisions).

## Tech stack

Python · FastAPI · Streamlit · PostgreSQL + pgvector · fastembed (bge-small) · Groq and Gemini through OpenAI-compatible APIs · MCP Python SDK · pytest · GitHub Actions · Codespaces · Streamlit Community Cloud · Neon

## Run it yourself

Open the repository in **GitHub Codespaces**; the database starts with sample data. Add `GROQ_API_KEY` (and optionally `LLM_API_KEY` for Gemini) as Codespaces secrets, then:

```bash
python scripts/ingest_docs.py         # build the policy search index
python scripts/create_demo_users.py   # demo accounts (password: shopease-demo)
streamlit run ui/app.py               # the web app
python -m pytest                      # the tests
```

The API, MCP server, evaluations and deployment are covered in [docs/development.md](docs/development.md).

## Repository layout

```
app/       agent, tools, router, pipeline, memory, sign-in, API, MCP server
ui/        web app
data/      policy documents and evaluation sets
db/        schema, sample data and migrations
scripts/   setup, evaluations, review tool, terminal chat, MCP client
tests/     automated tests
docs/      customer brief, architecture, development guide, decision records
```

## Limitations

- **Demo setup:** shared sample accounts and free-tier models with daily limits. Fine for a demo with synthetic data, not for production traffic.
- **Sending is simulated:** approved replies are stored, not emailed.
- **Search is meaning-based only:** exact terms such as product codes would benefit from adding keyword (hybrid) search.
- **Evaluation uses keyword grading,** which can mark a correctly worded answer as wrong.

The full list is in [docs/architecture.md](docs/architecture.md#limitations).
