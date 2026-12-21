# Step 1b (Part 5): Make the chatbot reliable

**Goal:** the chatbot never freezes, and keeps working when one AI provider is down.
**New file:** `app/llm.py` (the router). **Changed:** `app/config.py`, `app/agent.py`, `app/main.py`, `scripts/chat.py`.

## Why this step exists

On day one, Gemini's free tier said "503 busy" or didn't answer at all, and the chatbot waited for minutes.
Real AI systems always plan for this. The router uses three ideas:

| Idea | In simple words | Where |
|---|---|---|
| **Timeout** | Don't wait forever: give up after 20 seconds | `_make_openai_client` in `app/llm.py` |
| **Fallback** | If the first AI fails, ask the next one | the `for provider in self.providers` loop |
| **Cooldown** | If an AI just failed, skip it for 5 minutes | `_cooldown_until` |

The router looks exactly like the OpenAI client from the agent's point of view, so the agent loop didn't change.

## Settings (all optional; Codespaces secrets)

| Secret | Default | Meaning |
|---|---|---|
| `GROQ_API_KEY` | – | Groq key |
| `LLM_API_KEY` | – | Gemini key |
| `LLM_PROVIDERS` | `groq,gemini` | Order to try them in |
| `LLM_TIMEOUT_SECONDS` | `20` | When to give up on a silent provider |

No more `export` lines: the router reads the secrets directly.

## Check it

```bash
python -m pytest                          # 18 passed
python scripts/chat.py anna@example.com   # the "[answered by]" line shows which AI replied
```

## Interview story

> "On the first day, the free Gemini tier kept returning 503s and the chatbot froze, because the client
> library retried silently. I added a provider router: 20-second timeouts, fallback to a second provider,
> and a 5-minute circuit breaker so customers don't wait on a provider we already know is down. If every
> provider fails, the agent hands off to a human politely. I wrote an ADR for the change, and tests
> that simulate busy and silent providers."
