# ADR 0008: Free-tier public deployment

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

The project needs a public link so reviewers can try it without setting anything up. Constraints: no cost, no credit
card, and the same code as development. The app needs Python hosting with enough memory for the local embedding
model, PostgreSQL with pgvector, and a place for secrets.

## Decision

| Need | Choice | Why |
|---|---|---|
| Web app | **Streamlit Community Cloud** | Free, deploys straight from the GitHub repository, redeploys on every push, and has built-in secrets management. Enough memory for the ~70 MB embedding model. |
| Database | **Neon** (serverless PostgreSQL) | Free plan with no card and no time limit, pgvector and HNSW included, scales to zero when idle. Plain PostgreSQL, so no code changes. |
| AI models | Groq free tier first, Gemini as backup | Unchanged (ADR 0002). |
| Secrets | Streamlit secrets → environment variables | The app copies top-level Streamlit secrets into environment variables at start-up, so configuration works the same way everywhere (Codespaces secrets, `.env`, Streamlit Cloud). |
| Database setup | `scripts/setup_database.py --cloud` | One idempotent script: base schema, numbered migrations, policy index, demo accounts. It reads the connection string with a hidden prompt, so it never appears on screen or in shell history. |

Only the web app is deployed. The REST API and the MCP server stay for local and integration use; hosting the API
would need a second service and isn't needed for the demo.

## Consequences

**Good**
- A shareable link at no cost, updated automatically on every push to `main`.
- The deployed app runs the same pipeline, tests and evaluation targets as development.

**Trade-offs**
- **Cold starts:** the app sleeps after 12 hours without visitors, and Neon's compute pauses after 5 idle minutes.
  The first visit after a pause is slow.
- **Shared demo accounts:** anyone with the link can sign in, including as staff. Acceptable only because all data
  is synthetic. A per-session message cap limits use of the shared model quota, but a determined visitor could
  still exhaust the free tier for the day.
- **Hosting region:** Streamlit Community Cloud runs in the United States. Real customer data would need a region
  and provider chosen for data-protection requirements, and paid AI tiers that don't use prompts for training.
- **Free-tier limits can change** at any time, which is one more reason the code avoids provider-specific features.
