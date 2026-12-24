# Development guide

How to run, test, evaluate and deploy SupportPilot. For how it's designed, see [architecture.md](architecture.md).

## Set up (GitHub Codespaces)

1. Add Codespaces secrets for this repository:
   - `GROQ_API_KEY` and/or `LLM_API_KEY` (Gemini). Providers without a key are skipped.
   - Optional: `AUTH_SECRET` (32+ random characters), which signs API tokens. Create one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
2. Open the repository in a codespace. The dev container starts PostgreSQL with pgvector and loads the sample data.
3. Prepare the search index and the demo accounts:

```bash
python scripts/ingest_docs.py         # cut the policies into sections and embed them (re-run after edits)
python scripts/create_demo_users.py   # password shopease-demo for all demo accounts
```

Optional settings (environment variables): `LLM_PROVIDERS` (order, default `groq,gemini`), `GROQ_MODEL`, `GEMINI_MODEL`, `LLM_TIMEOUT_SECONDS` (default 20), `DEMO_MODE` (default `true`).

## Run

| Command | What it starts |
|---|---|
| `streamlit run ui/app.py` | The web app on port 8501. `DEMO_MODE=false` hides the demo helpers |
| `python scripts/chat.py anna@example.com` | A terminal chat that prints every step (tools, check, tickets, memory) |
| `python scripts/review_tickets.py` | A terminal review queue for draft replies |
| `python -m uvicorn app.main:app --reload` | The REST API; interactive docs at `/docs` |
| `python scripts/mcp_demo.py` | An MCP client tour of the staff tools; add `--ask "…"` for a generic agent |

Demo accounts (synthetic data), password `shopease-demo`: customers `anna@example.com`, `ravi@example.com`, `lucia@example.com`; support team `agent@shopease.example`.

### Using the API

Sign in with `POST /auth/login` (email and password) and send the returned token as `Authorization: Bearer <token>`. On `/docs`, use the **Authorize** button. Endpoints: `POST /chat`, `POST /conversations/end`, `GET /me/memory`, `GET /health`.

### Connecting an MCP client

Any MCP client that can start a local server can use the staff tools. A typical configuration:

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

The server offers `lookup_order`, `list_customer_orders`, `search_policies`, `list_open_tickets`, `get_ticket`, `get_customer_history` (all read-only) and `create_ticket`, plus the resources `policy://index` and `policy://{doc_id}`.

## Test

```bash
python -m pytest
```

82 tests, run on every push by GitHub Actions. They use a scripted model, so they're fast, free and repeatable. They cover the agent loop, access control, the provider router, document search, customer memory, the MCP server, sign-in and tokens, the web app (with Streamlit's test runner), answer checking and triage.

## Use the Sentinel gateway

```bash
bash scripts/start_sentinel.sh      # first terminal: starts Sentinel on port 8000 and leaves it running
streamlit run ui/app.py             # second terminal
```

The first run downloads [Sentinel](https://github.com/suyogkadam1996/sentinel-llm-gateway) next to this
folder and saves its address and an app key in `.env`. "Behind the scenes" in the web app then shows
`sentinel` as the provider. To go back, delete the two `SENTINEL_` lines from `.env`.
See [ADR 0009](decisions/0009-ai-gateway.md).

## Evaluate

| Command | Measures |
|---|---|
| `python scripts/eval_retrieval.py` | Policy search on 20 labelled questions: hit@1, hit@3, and score ranges for setting the minimum score |
| `python scripts/eval_conversations.py` | The whole system on 50 labelled conversations: deflection, accuracy, handoffs, data leaks, response time |

The conversation evaluation uses the real model, runs each case in a database transaction that is rolled back, and retries cases that hit provider errors. On free tiers, slow it down with `--delay 15`; use `--limit N` or `--only policy` for quick checks. Results are saved in `data/eval/results/`.

## Deploy (free tiers)

The public demo runs on **Streamlit Community Cloud** (web app) and **Neon** (PostgreSQL with pgvector). See [ADR 0008](decisions/0008-free-tier-deployment.md).

1. Create a Neon project and copy its connection string.
2. From a codespace, run `python scripts/setup_database.py --cloud`. It asks for the connection string without displaying it, then creates the tables, sample data, search index and demo accounts. It's safe to run again.
3. On Streamlit Community Cloud, deploy this repository with `ui/app.py` as the main file, and add the secrets `DATABASE_URL`, `GROQ_API_KEY` and optionally `LLM_API_KEY`.

Every push to `main` redeploys the app.
