# ADR 0009: Send all AI calls through an AI gateway (optional)

**Status:** accepted · **Date:** 2026-12-24

## Context

SupportPilot talks to the AI providers directly. Customer emails and phone numbers in messages reach
them unchanged, there is no spending limit, and the backup logic lives inside this app.
[Sentinel](https://github.com/suyogkadam1996/sentinel-llm-gateway) solves this for all apps in one
place, and speaks the format we already use.

## Decision

1. **Two settings switch it on:** `SENTINEL_URL` and `SENTINEL_API_KEY`. Without them nothing changes.
2. **When it is on, it is the only provider.** A direct backup would send a message to an AI that
   the gateway has just refused, or without hiding private details. Sentinel has its own backups.
3. **A refused message gets a short, polite answer** and no ticket. It is not tried again.
4. **One attack check per customer message.** The later steps (answer checker, ticket sorting, memory)
   tell Sentinel that the message was already checked. Its free rules still run.
5. **A longer timeout (50 seconds),** because Sentinel may try several models first.

## Consequences

**Good**
- Private details are hidden, attacks are refused, and costs per app are visible, with about 40 lines
  of code here.

**Trade-offs**
- If Sentinel is down, SupportPilot can't answer. Customers then get the "a colleague will get back to
  you" message, as with any AI problem.
- The public demo still calls the providers directly until Sentinel has a public address.
- Requests with tools are not cached, so the cache does not save much for this app.
