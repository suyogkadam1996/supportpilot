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

![Process flow: one support conversation from sign-in to sign-out, with the support team's review](docs/images/process-flow.png)

1. The customer signs in and asks a question. Their identity comes from the sign-in, never from the message.
2. SupportPilot loads what it remembers about the customer, and the AI agent looks up orders or searches the shop's policies (up to five steps).
3. A separate **answer check** confirms that every fact is backed by that data. If it isn't, or a person is needed, a **ticket** is created with a draft reply.
4. A support colleague approves, edits or rejects the draft. Nothing is sent without a person.
5. When the customer has nothing else to ask, the chat ends with a thank-you, and the service saves what to remember next time.

## Architecture

![Architecture: people, interfaces, the message pipeline, AI models and data](docs/images/architecture.png)

Three interfaces (web app, REST API, MCP server) share one message pipeline and one PostgreSQL database. The LLM router hides the model provider, so Groq can fail over to Gemini without code changes. Details, including a step-by-step sequence of one message and the security model, are in [docs/architecture.md](docs/architecture.md).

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
- **Optional AI gateway:** all AI calls can go through [Sentinel](https://github.com/suyogkadam1996/sentinel-llm-gateway), which hides private details, refuses attacks and tracks costs. ([ADR 0009](docs/decisions/0009-ai-gateway.md))

All nine decision records, with their trade-offs, are in [docs/decisions](docs/decisions).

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
docs/      customer brief, architecture, development guide, decision records, diagrams
```

## Limitations

- **Demo setup:** shared sample accounts and free-tier models with daily limits. Fine for a demo with synthetic data, not for production traffic.
- **Sending is simulated:** approved replies are stored, not emailed.
- **Search is meaning-based only:** exact terms such as product codes would benefit from adding keyword (hybrid) search.
- **Evaluation uses keyword grading,** which can mark a correctly worded answer as wrong.

The full list is in [docs/architecture.md](docs/architecture.md#limitations).
