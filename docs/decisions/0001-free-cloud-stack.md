# ADR 0001: Use a free, cloud-based stack

- **Status:** Accepted
- **Date:** 2026-12-21

> **Why ADRs exist:** An Architecture Decision Record (ADR) is a short note that says what we decided,
> why, and what we gave up. Teams keep them so a new engineer (or an interviewer) can see the
> reasoning, not just the result. Each important decision in this project gets one.

## Context

- The project must cost nothing.
- The development laptop has 4 GB of RAM and no NVIDIA GPU. It cannot run a local LLM, and Docker
  with Postgres would leave almost no memory for anything else.
- The project must still look like real company work: an API, a real database, tests and CI.

## Decision

| Need | Choice | Why |
|---|---|---|
| Where code runs | **GitHub Codespaces** (2-core machine) | Free monthly hours; full Linux machine with Docker in the browser; the laptop only needs a browser |
| LLM | **Gemini API free tier**, called through its **OpenAI-compatible endpoint** | Free, supports tool calling. The OpenAI-compatible format means we can switch to Groq, OpenAI or a local model by changing three settings, not the code |
| Backup LLM | **Groq free tier** | Also OpenAI-compatible; useful when Gemini rate limits are hit |
| Database | **PostgreSQL 16 with pgvector**, in Docker inside Codespaces | One database for normal data (orders, tickets) and vectors (step 2). Postgres is the most common database in companies |
| API | **FastAPI** | Standard for Python AI services; gives free interactive docs at `/docs` |
| Agent framework | **None for now. A hand-written loop** | So we understand exactly what frameworks like LangGraph do for us before using one |

## Consequences

**Good**
- €0 cost. Any laptop works.
- Switching LLM provider is a config change.

**Trade-offs we accept**
- **Rate limits.** Free tiers cap requests per minute and per day. Fine for development, not for real users.
- **Data privacy.** The free Gemini tier may use prompts to improve Google's products, so we only use fake data.
  A real client would need the paid tier, a cloud provider's private endpoint (Vertex AI, Bedrock, Azure),
  or a self-hosted model.
- **Codespaces hours are limited.** We must stop the codespace after each session.
