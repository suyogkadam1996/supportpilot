# Architecture

How SupportPilot is put together, and why. For setup and commands, see [development.md](development.md). For the problem it solves and its success targets, see the [customer brief](customer-brief.md).

![Architecture](images/architecture.png)

## Components

| Component | File(s) | Responsibility |
|---|---|---|
| Web app | `ui/app.py` | Sign-in, customer chat, support team review queue |
| REST API | `app/main.py` | The same features for other systems, secured with JWT tokens |
| Pipeline | `app/pipeline.py` | One message, end to end: memory → agent → answer check → triage |
| Agent loop | `app/agent.py` | Calls the model with tools until it can answer (max. 5 steps) |
| Tools | `app/tools.py` | Order lookup, policy search, tickets, "forget me"; each bound to the signed-in customer |
| LLM router | `app/llm.py` | One interface to several providers: timeouts, retries, fallback, circuit breaker |
| Policy search (RAG) | `app/rag.py` | Section-level chunks, local embeddings (bge-small via fastembed), pgvector search |
| Answer check | `app/checker.py` | A second model call that verifies every fact against the evidence; fails closed |
| Triage | `app/triage.py` | Category, priority, sentiment, summary and a grounded draft reply for each ticket |
| Structured output | `app/structured.py` | JSON mode + Pydantic validation, one retry with the error, safe fallback |
| Customer memory | `app/memory.py` | Long-term memory per customer, written once per conversation |
| Human review | `app/review.py` | Approve, edit or reject drafts; edits tracked to measure draft quality |
| Sign-in | `app/auth.py` | Salted scrypt password hashes, HS256 JWTs, customer and staff roles |
| MCP server | `app/mcp_server.py` | Staff tools for any MCP client: six read-only, one that creates tickets |

## The journey of one message

The business view is the [process flow](images/process-flow.png). The technical view of the same journey:


```mermaid
sequenceDiagram
    actor C as Customer
    participant W as Web app
    participant P as Pipeline
    participant A as Agent
    participant L as LLM router
    participant T as Tools
    participant DB as PostgreSQL
    participant K as Answer check

    C->>W: "When will my knife set arrive?"
    W->>P: message + signed-in customer
    P->>DB: load memory and open tickets
    P->>A: message + background
    A->>L: question + tool descriptions
    L-->>A: call lookup_order(SE-1002)
    A->>T: lookup_order
    T->>DB: order, only if it belongs to this customer
    DB-->>T: shipped, DPD, tracking number
    T-->>A: result
    A->>L: tool result
    L-->>A: draft answer
    A-->>P: answer + evidence
    P->>K: answer + evidence
    K->>L: is every fact supported?
    alt supported
        K-->>P: approved
        P-->>W: answer
    else unsupported or unsure
        K-->>P: held back
        P->>DB: ticket, triaged with a draft reply
        P-->>W: "A colleague will get back to you"
    end
    W-->>C: reply
```

## Security model

- **Identity:** passwords are stored as salted scrypt hashes. The API reads the customer from a signed token (HS256, 8 hours); request bodies never carry an identity.
- **Data access:** every tool is bound to the signed-in customer by the server. The model chooses *which* order, never *whose*. Ownership is checked again in SQL.
- **Untrusted model output:** tool names, arguments, JSON and memory updates are validated before use. Invalid output becomes an error message or a safe default.
- **Grounding:** factual answers are checked against the evidence before sending, and the check fails closed.
- **Memory:** labelled as data, never instructions, to reduce persistent prompt injection; no sensitive data is stored; removal is limited to the customer's own memories; customers can ask to be forgotten.
- **Staff tools (MCP):** a separate server and role, least privilege (no refunds, cancellations, deletions or outgoing messages), path-safe resources, and an audit log of every call.
- **Secrets:** kept in Codespaces or Streamlit secrets and read from environment variables; none are in the repository or its history.

## Data model

| Table | Holds |
|---|---|
| `customers` | Sample customers and their password hashes |
| `orders` | Orders with status, items, carrier and tracking number |
| `tickets` | Handoffs to a person: triage fields, AI draft, review decision and final reply |
| `doc_chunks` | Policy sections with 384-dimension embeddings (HNSW index, cosine distance) |
| `customer_memories` | Preferences, facts, ongoing issues and conversation summaries per customer |
| `staff_users` | Support team accounts |

The schema is created by `db/init.sql`, then changed by numbered migrations (`db/002` … `db/005`) that are safe to run again.

## Design decisions

The reasoning behind each choice. Full records, with alternatives and trade-offs, are in [decisions/](decisions).

| Decision | Why |
|---|---|
| **Agent loop written directly, no framework** | The loop is short and easy to follow. Every step can be traced and tested. A framework can be added later if the workflow grows. |
| **Access control enforced in the tools, not in the prompt** | The server decides *who* the customer is; the model only chooses *which* order to look at. Prompt injection can't widen access. |
| **Model output treated as untrusted input** | Unknown tools, malformed arguments and invalid values are caught and returned to the model as errors instead of crashing the service. |
| **Provider router with timeout, fallback and circuit breaker** | Free-tier providers proved unreliable during testing. A slow provider is dropped after 20 seconds and skipped for five minutes. If every provider fails, the customer gets a clear handoff message. See [ADR 0002](decisions/0002-groq-first-with-fallback.md). |
| **Optional AI gateway** | With two settings, all AI calls go through [Sentinel](https://github.com/suyogkadam1996/sentinel-llm-gateway), which hides private details, refuses attacks and tracks costs. It is then the only provider, because a direct backup would go around the protection. See [ADR 0009](decisions/0009-ai-gateway.md). |
| **OpenAI-compatible API for all providers** | Changing or reordering providers is a configuration change, not a code change. |
| **PostgreSQL with pgvector** | One database for both business data and document search; no separate vector database to run. |
| **Retrieval as a tool the agent calls** | The agent decides when a question needs policy information and can combine it with order data ("can I still return this order?"). |
| **Section-level chunks, local embedding model** | Each section covers one rule, so results are complete and easy to cite. The model (bge-small, run with fastembed) is free, needs no GPU, and documents never leave the system. See [ADR 0003](decisions/0003-rag-design.md). |
| **Answers grounded in retrieved text, with citations** | The agent may only state time frames, costs and rules that appear in the retrieved sections, and must name the source. This targets the most common LLM failure: confident, invented details. |
| **Second model call checks factual answers before they are sent** | Prompt rules reduce invented details but don't prevent them. The check fails closed: if it can't run, a human answers instead. See [ADR 0004](decisions/0004-answer-checking-and-triage.md). |
| **Structured output validated in code** | Triage results must match a strict schema (fixed categories and priorities, confidence 0–1). Invalid output is retried once with the error, then replaced by safe defaults that flag the ticket for a person. |
| **Long-term memory stored per customer, written once per conversation** | One model call per conversation (not per message) adds or removes memories as validated JSON. Memories are tied to the customer by the server, never store sensitive data or instructions, and are shown to the agent as labelled background data to reduce persistent prompt injection. See [ADR 0005](decisions/0005-customer-memory.md). |
| **A separate MCP server for support staff** | Staff handle many customers, so their tools take a customer email; customers' tools never do. Seven tools, six read-only, one that creates tickets, and nothing that moves money or deletes data. Both servers share the same business logic and ownership checks. See [ADR 0006](decisions/0006-mcp-server.md). |
| **Drafts are never sent automatically** | The model does the sorting and writing; a person approves. Edits are tracked separately from approvals to measure draft quality. |
| **Identity comes from sign-in, not from the request** | Passwords are stored as salted scrypt hashes. The API issues signed, expiring tokens (JWT, 8 hours) and reads the customer from the token, so a client can't ask for someone else's data by changing a field. Customers and staff have separate roles. See [ADR 0007](decisions/0007-web-app-sign-in-and-evaluation.md). |
| **Web app on the same pipeline** | Streamlit keeps the interface in Python. It calls the same pipeline as the API, so behaviour is identical. In demo mode it shows the sample accounts on the sign-in page, example questions, and a panel explaining how each answer was produced; `DEMO_MODE=false` removes them. After each answer, a short pause triggers an "anything else?" follow-up, and ending the chat saves the customer's memory. A per-session message cap protects the free-tier quota. |
| **End-to-end evaluation against the brief's targets** | 50 labelled conversations run through the real pipeline and model, each inside a database transaction that is rolled back, and are scored for deflection, accuracy, correct handoffs and data leaks. Keyword grading is strict and transparent; failures are listed for review. |
| **Tests use a scripted model** | The agent's logic is tested quickly, for free and with repeatable results. Retrieval quality is measured separately against a fixed set of questions. |

## Limitations

- Demo accounts share one password, and there is no sign-up, password reset or account lockout after repeated failed sign-ins.
- The public demo has shared accounts: any visitor can use the staff review page. It holds only synthetic data. The hosted app sleeps after 12 hours without visitors and takes a moment to wake.
- Free-tier providers have rate limits, so the setup is suitable for development and demos, not production traffic.
- Document search uses meaning only. Exact terms such as product codes would benefit from keyword (hybrid) search.
- Checked answers take two model calls. The end-to-end evaluation measures the whole pipeline; the checker's own accuracy hasn't been measured separately.
- The evaluation grades answers by keywords, which can fail a correct answer phrased in an unexpected way.
- Reviewed replies are stored, not emailed; sending is simulated.
- Memory de-duplication is exact-match only, so near-identical memories can build up over time.
- The MCP server runs over stdio only. Remote access over HTTP would need authentication (OAuth), which isn't built yet.
