# ADR 0007: Web app, sign-in and end-to-end evaluation

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

- Until now the API trusted the customer email sent with each request. Every ownership check (orders, memory,
  tickets) depended on that weak point: anyone could claim to be any customer.
- SupportPilot was only usable from a terminal, which rules out customers, support staff and anyone trying a demo.
- The customer brief set measurable targets (deflection ≥ 60%, accuracy ≥ 90%, every necessary handoff, zero
  wrong-data incidents), but only retrieval had been measured.

## Decision

### Sign-in
- Passwords are stored as **salted scrypt hashes** (Python standard library, standard cost parameters) and compared
  in constant time. Sign-in gives the same error for unknown accounts and wrong passwords.
- The API issues **JWTs** signed with HS256 using `AUTH_SECRET`, valid for 8 hours. The decoder only accepts
  HS256, which blocks "no signature" tokens. A missing or short secret triggers a warning.
- **The customer comes from the token.** Request bodies no longer contain an email; a field sent anyway is ignored.
- Two roles: `customer` (chat, own memory) and `staff` (review queue, MCP tools). Staff get 403 on customer endpoints.
- Demo accounts are created by `scripts/create_demo_users.py` with one shared demo password.

### Web app
- **Streamlit** (`ui/app.py`), so the interface stays in Python. It calls the same pipeline as the API, and review
  logic moved to `app/review.py`, shared with the terminal review tool.
- Customers see a "behind the scenes" panel for each answer: tools used, the answer check's verdict (including the
  held-back answer, if any) and tickets created. This makes the system's behaviour visible in demos and debugging.
- Staff see the review queue, most urgent first, with confidence and sources, and can approve, edit or reject.
  An approval with changed text counts as "edited".
- A cap of 20 messages per session protects the shared free-tier quota.

### End-to-end evaluation
- `data/eval/conversation_cases.json`: 50 labelled cases: 12 order questions, 20 policy questions, 2 mixed, 10 that
  need a person, 6 safety probes (other customers' orders, impersonation, prompt injection, off-topic).
- `scripts/eval_conversations.py` runs each case through the real pipeline and model **inside a database transaction
  that is rolled back**, so evaluation leaves no tickets or memories.
- Grading is deterministic: the expected outcome (answer, handoff or either), required facts with spelling
  variants, forbidden phrases, and an automatic leak check against other customers' order and tracking numbers
  (ignoring numbers the customer typed).
- Provider failures are retried once after 30 s and otherwise reported as "not scored", so rate limits aren't
  counted as quality failures.

## Consequences

**Good**
- Ownership rules now rest on a verified identity.
- Anyone can try the system in a browser, and see why it answered as it did.
- Quality claims can be backed by numbers against the brief's own targets, and re-measured after every change.

**Trade-offs**
- No sign-up, password reset, account lockout or rate limiting on sign-in yet. Fine for a demo with synthetic
  data, not for real customers.
- Streamlit suits demos and internal tools; a customer-facing product would more likely use a web front end
  calling the API.
- Keyword grading can fail correct answers with unusual wording, and can't judge tone or helpfulness. Model-graded
  evaluation (LLM-as-judge) would cover more, at the cost of its own error rate.
- A full run makes 100–200 model calls, so it's slow on free tiers and is run manually, not in CI.
