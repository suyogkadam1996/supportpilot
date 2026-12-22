# ADR 0004: Answer checking, ticket triage and human review

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

- The customer brief targets zero invented order details or policies, and asks that unsure cases go to a
  human with a summary.
- Prompt rules alone don't guarantee grounded answers: in early testing the agent invented a delivery estimate.
- Tickets arrived without category or priority, so urgent issues waited behind simple questions.

## Decision

1. **One pipeline per message** (`app/pipeline.py`): agent → answer check → triage → reply. The API and the
   terminal client share it, so every entry point behaves the same way.
2. **Answer check** (`app/checker.py`): when an answer used tools, a separate model call compares every factual
   claim with the evidence the agent actually received. The answer is sent only if it is supported with
   confidence ≥ 0.7. Otherwise it is held back, the customer is told a colleague will reply, and a ticket records
   the held-back answer and the reason.
   - Small talk (no tools used) is not checked, which saves a model call on most greetings.
   - The check **fails closed**: if it can't run, the answer is held back.
3. **Triage** (`app/triage.py`): every ticket created in a turn gets a category, priority, sentiment, summary,
   draft reply and confidence. The draft is grounded in policy sections retrieved for the ticket itself, because
   the agent may have handed off without searching.
   - Triage can raise a ticket's priority but never lower it.
4. **Structured output** (`app/structured.py`): JSON mode plus Pydantic validation, one retry with the validation
   error fed back, then safe fallback values (confidence 0, a note asking a human to read the conversation).
5. **Human review** (`scripts/review_tickets.py`): drafts are never sent automatically. Reviewers see tickets
   most urgent first, with confidence and sources, and approve, edit or reject them. Edits are recorded
   separately from approvals so draft quality can be measured.
6. **Retrieval threshold raised to 0.6**, based on the evaluation run: real questions scored ≥ 0.638 and unrelated
   ones ≤ 0.538 (see ADR 0003).

## Consequences

**Good**
- Unsupported answers are stopped before they reach the customer, and the human sees why.
- Urgent tickets surface first, and most replies need only a quick approval.
- Every failure path (bad JSON, AI unavailable, unsupported answer) ends with a ticket a person can act on.

**Trade-offs**
- Answers that use tools now take two model calls, which adds latency and uses more of the free-tier quota.
- The checker is itself a model and can be wrong in both directions. Its decisions should be measured on a
  labelled set (stage 7), and the 0.7 cut-off tuned from that.
- Failing closed means a provider outage turns factual questions into tickets. That's acceptable for support,
  where a wrong answer about money costs more than a delayed one.
