# ADR 0003: How the agent answers policy questions (RAG design)

- **Status:** Accepted (threshold updated 2026-12-22, see below)
- **Date:** 2026-12-21

## Context

Customers ask about returns, refunds, delivery and warranty. Without the shop's documents the model
either refused or invented details: in testing it told a customer an order "should arrive within the next
few days" with nothing to support it. The customer brief sets a target of zero invented policies.

## Decision

| Question | Choice | Why |
|---|---|---|
| Where documents live | Markdown files in `data/policies`, loaded by `scripts/ingest_docs.py` | Easy to read, review and change in git. Ingestion is separate from answering because it is slow and rare. |
| How documents are split | One chunk per `##` section, prefixed with the document title and heading | Each section covers one rule, so results are complete and citable. Fixed-size chunks could cut a rule in half. |
| Embedding model | `BAAI/bge-small-en-v1.5` (384 dimensions) via **fastembed**, on the CPU | Free, no rate limits, documents stay local. fastembed uses ONNX instead of PyTorch, so it installs and runs comfortably on a 2-core codespace. Questions and passages are embedded differently, as the model expects. |
| Vector storage | `doc_chunks` table in PostgreSQL with pgvector, HNSW index, cosine distance | Reuses the existing database; HNSW keeps search fast as the document set grows. |
| When to retrieve | A `search_policies` tool the agent calls | The agent decides when a question needs policy information, and can combine it with order data in one answer. |
| Guarding against invented answers | Prompt rules: answer only from retrieved sections, cite the source, never estimate dates; the tool returns an explicit "do not guess" note when nothing matches; a minimum similarity score (0.3) drops clearly unrelated sections | Layered defence: retrieval narrows the facts, instructions limit the answer to them, and the empty-result note covers the gap. |
| Measuring quality | `scripts/eval_retrieval.py` with 20 labelled questions (hit@1, hit@3, score ranges) | Changes to chunking, model or threshold are judged by numbers, not impressions. |

## Consequences

**Good**
- Policy answers are grounded in the shop's text and traceable to a section.
- Changing a policy is a document edit plus re-running the ingest script.

**Trade-offs**
- Meaning-based search can miss exact terms such as product codes. Adding keyword search (hybrid) is the
  natural next step if that becomes a problem.
- The threshold started at a deliberately permissive 0.3.
- Prompt rules reduce invented details but don't guarantee their absence. An answer-level evaluation
  (planned in stage 7) will check this directly.

## Update (2026-12-22): measured results and new threshold

Evaluation with the real model (`scripts/eval_retrieval.py`): hit@1 **65%** (11/17), hit@3 **94%** (16/17),
compared with 29% and 59% for a word-matching baseline on the same questions. Real questions scored ≥ 0.638,
unrelated ones ≤ 0.538, so the minimum score was raised from 0.3 to **0.6**. Off-topic questions now return
no sections at all. The one top-3 miss ("Can I send back a pan I don't like?" matched "Items that cannot be
returned") is a candidate for hybrid search or reranking.
