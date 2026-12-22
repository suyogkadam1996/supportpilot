# ADR 0002: Groq first, Gemini as backup, with automatic fallback

- **Status:** Accepted (changes the LLM choice in ADR 0001)
- **Date:** 2026-12-21

> **Why a second ADR:** decisions change when we learn something new. We don't edit the old ADR;
> we write a new one that says what changed and why. That history is valuable to the team.

## Context

ADR 0001 chose Gemini's free tier as the only AI provider. On the first real test (21 Dec 2026):

- `gemini-3.8-flash` returned **503 (server busy)**.
- `gemini-3.5-flash-lite` **timed out** after 30 seconds.
- The chatbot **froze for minutes**, because the OpenAI library retried silently with no time limit we controlled.
- Other developers on Google's forum reported the same 503 errors and timeouts on the free tier.
- Groq's free tier (`openai/gpt-oss-20b`) answered immediately and handled tool calls correctly.

## Decision

1. **Use a list of providers, tried in order:** Groq first, then Gemini. The order is a setting (`LLM_PROVIDERS`), not code.
2. **Timeout:** give up on a provider after 20 seconds (`LLM_TIMEOUT_SECONDS`).
3. **No hidden retries:** the library's own retries are off (`max_retries=0`). The router decides what happens next.
4. **Fallback:** on timeouts, connection errors, rate limits (429), server errors (5xx), bad keys (401/403) or unknown models (404), try the next provider.
5. **Cooldown (circuit breaker):** a provider that just failed is skipped for 5 minutes, so customers don't wait for it to fail again on every message.
6. **Last resort:** if every provider fails, the customer gets a polite "a colleague will get back to you" message, never a crash or a frozen screen.

## Consequences

**Good**
- The chatbot keeps working when one free provider has problems.
- Switching or reordering providers needs no code change.
- This is how production AI systems are built (often with a gateway such as LiteLLM, which we use in project 14, Sentinel).

**Trade-offs**
- Different providers can give slightly different answers. Our tests and evals must pass on each one.
- Groq's free limits are also changing, which is one more reason to keep two providers.
- When switching provider mid-conversation, provider-specific message fields are removed; that is handled in `app/llm.py`.

## Update (2026-12-22): rejected requests (HTTP 400)

During the first end-to-end evaluation, Groq occasionally answered 400 Bad Request. With tool calling this is
usually `tool_use_failed`: the model produced a malformed tool call. It's a one-off generation failure, not an
outage. The router now retries a 400 once on the same provider, then tries the next provider, **without** a
cooldown, because the provider itself is healthy. The provider's error code is kept in the error message for
diagnosis. The evaluation script also records an unexpected error for one case and carries on with the rest.
