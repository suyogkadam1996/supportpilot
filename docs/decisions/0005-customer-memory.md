# ADR 0005: Long-term customer memory

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

The customer brief lists lost context as a pain: when a customer writes again, agents re-read old emails to know
their history. Until now SupportPilot only had short-term memory (the current conversation).

## Decision

1. **Storage:** a `customer_memories` table in PostgreSQL, one row per memory, tied to a customer by the server.
   Kinds: `preference`, `fact`, `issue`, and a one-line `conversation` summary. No separate memory service:
   the data is small and relational, and reusing Postgres keeps one place to secure and back up.
2. **Writing:** once per conversation, when it ends (`end_conversation`, `POST /conversations/end`). A model call
   receives the transcript and the existing memories with their ids, and returns validated JSON: memories to
   **add**, ids to **remove** because they're outdated, and a **summary**. This add/remove pattern follows
   memory libraries such as Mem0. Writing per conversation rather than per message costs one call instead of
   many, and the model judges importance with the whole conversation in view.
3. **Reading:** before every answer, the most recent memories (max 15) and the customer's open tickets are added
   to the agent's system message as a clearly labelled **background data** block. Open tickets come straight from
   the tickets table, so they're always current.
4. **Safety**
   - Memories are bound to the signed-in customer, and removal ids returned by the model are checked against that
     customer's own memories.
   - The model is told not to store passwords, payment details, health information, order statuses or policies
     (those are looked up live), or instructions aimed at the assistant.
   - Memory text is labelled as data and the agent is told never to follow instructions inside it, which reduces
     **persistent prompt injection** (an instruction saved once and replayed in every later conversation).
   - Customers can erase their memory through the `forget_my_memory` tool, in line with the privacy policy.
5. **Limits:** max 30 memories per customer; the oldest conversation summaries are dropped first. Exact
   duplicates are skipped.
6. **Checking:** memory is included in the evidence given to the answer checker, so answers that rely on it
   ("your ticket #12 is being handled") aren't wrongly held back.

## Consequences

**Good**
- Returning customers don't repeat themselves, and open issues are visible to the agent straight away.
- Bad model output leaves memory unchanged (safe fallback).

**Trade-offs**
- Memory is only as good as the extraction call. Wrong memories are possible; they're labelled as possibly
  outdated, can be replaced in later conversations, and can be erased by the customer.
- Answers that use only memory (no tools) are not checked by the answer checker. They draw on our own stored
  data, but this should be revisited if memory is used for more than personalisation.
- Labelling memory as data reduces prompt-injection risk but doesn't remove it. It will be tested directly in
  the red-teaming project.
- Duplicate detection is exact-match only. Near-duplicates ("prefers email" / "likes email contact") can
  accumulate; embedding-based de-duplication would fix this.
