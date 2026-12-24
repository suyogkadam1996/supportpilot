"""The LLM router: try the main AI provider, and switch to the backup if it fails.

WHY THIS FILE EXISTS (Part 5)
On day one, Gemini's free tier answered "503 busy" or didn't answer at all, and the chatbot
froze. This router fixes that with three ideas companies use in every AI system:

1. TIMEOUT    Don't wait forever. Give up on a provider after a few seconds.
2. FALLBACK   If one provider fails, try the next one in the list. A rejected request
              (HTTP 400, e.g. the model wrote a broken tool call) is first retried once.
3. COOLDOWN   If a provider just failed, skip it for 5 minutes instead of making every
              message wait for it to fail again. (Engineers call this a "circuit breaker".)

The router looks exactly like the OpenAI client to the agent (router.chat.completions.create),
so agent.py didn't need to change at all. This is called the "same interface" trick.
"""

import time
from types import SimpleNamespace
from typing import Any, Callable

import openai
from openai import OpenAI

from app.config import GATEWAY, Provider

# Errors that mean "this provider has a problem right now, try another one".
# WHY these: timeouts and connection drops (no answer), 429 (rate limit used up),
# 5xx (provider busy or broken), 401/403 (bad key), 404 (model name changed).
SWITCHABLE_ERRORS = (
    openai.APITimeoutError,
    openai.APIConnectionError,
    openai.RateLimitError,
    openai.InternalServerError,
    openai.AuthenticationError,
    openai.PermissionDeniedError,
    openai.NotFoundError,
)

# How often to repeat a request the provider rejected as invalid (HTTP 400) before moving on.
BAD_REQUEST_RETRIES = 1

# Message fields every OpenAI-compatible provider understands.
STANDARD_FIELDS = {"role", "content", "tool_calls", "tool_call_id", "name"}


class LLMUnavailableError(Exception):
    """Every provider failed. The agent turns this into a polite "a human will help you" reply."""


class LLMRefusedError(LLMUnavailableError):
    """The gateway refused this message as an attack. No other AI may be asked."""


class LLMRouter:
    def __init__(
        self,
        providers: list[Provider],
        timeout_seconds: float = 20,
        cooldown_seconds: float = 300,
        client_factory: Callable[[Provider, float], Any] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        if not providers:
            raise LLMUnavailableError(
                "No AI provider has a key. Add GROQ_API_KEY (or LLM_API_KEY for Gemini) as a Codespaces secret."
            )
        self.providers = providers
        self.cooldown_seconds = cooldown_seconds
        self._clock = clock
        self._cooldown_until: dict[str, float] = {}
        self.last_provider: str | None = None  # which provider answered last (shown in the chat)
        factory = client_factory or _make_openai_client
        self._clients = {p.name: factory(p, p.timeout_seconds or timeout_seconds) for p in providers}
        # Same shape as the OpenAI client, so the agent can't tell the difference.
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, *, messages: list[dict[str, Any]], **kwargs: Any) -> Any:
        kwargs.pop("model", None)  # each provider uses its own model name from settings
        # Headers are notes for our gateway. Other providers don't get them.
        gateway_headers = kwargs.pop("extra_headers", None)
        errors = []
        now = self._clock()
        for provider in self.providers:
            # 3. COOLDOWN: skip providers that failed recently.
            if self._cooldown_until.get(provider.name, 0) > now:
                errors.append(f"{provider.name}: cooling down after a recent failure")
                continue

            # When switching provider mid-conversation, send only standard fields.
            # WHY: each provider adds its own extra fields (Gemini: "thought signatures",
            # Groq: "reasoning"). A different provider may reject fields it doesn't know.
            to_send = messages if provider.name == self.last_provider else _standard_only(messages)

            for _attempt in range(1 + BAD_REQUEST_RETRIES):
                try:
                    extra = {"extra_headers": gateway_headers} if gateway_headers and provider.name == GATEWAY else {}
                    response = self._clients[provider.name].chat.completions.create(
                        model=provider.model, messages=to_send, **kwargs, **extra
                    )
                except openai.BadRequestError as exc:
                    # The gateway's safety check said no. Asking again, or asking another AI,
                    # would go around the protection.
                    if _error_detail(exc) == "attack_blocked":
                        raise LLMRefusedError("The gateway refused this message.") from exc
                    # A 400 means THIS request failed, not the provider. With Groq it's usually
                    # "tool_use_failed": the model wrote a broken tool call. Asking again usually
                    # works, so retry once, then try the next provider, without a cooldown
                    # (the provider itself is healthy).
                    errors.append(f"{provider.name}: bad request ({_error_detail(exc)})")
                    continue
                except SWITCHABLE_ERRORS as exc:
                    # 2. FALLBACK: remember the failure and move on to the next provider.
                    # WHY no cooldown for a single provider: there is nothing to switch to, so
                    # skipping it would only turn a short problem into a long one.
                    if len(self.providers) > 1:
                        self._cooldown_until[provider.name] = now + self.cooldown_seconds
                    errors.append(f"{provider.name}: {type(exc).__name__}")
                    break

                self.last_provider = provider.name
                return response

        raise LLMUnavailableError("All AI providers failed: " + "; ".join(errors))


def _error_detail(exc: openai.APIStatusError) -> str:
    """A short reason from the provider's error, e.g. 'tool_use_failed', for logs and evaluations."""
    body = exc.body if isinstance(exc.body, dict) else {}
    error = body.get("error", body) if isinstance(body.get("error", body), dict) else {}
    return str(error.get("code") or error.get("message") or exc.message)[:120]


def _make_openai_client(provider: Provider, timeout_seconds: float) -> OpenAI:
    # 1. TIMEOUT. max_retries=0 because the ROUTER decides what to do next. The library's own
    # retries were the reason the first chat waited for minutes on a busy server.
    return OpenAI(
        base_url=provider.base_url,
        api_key=provider.api_key,
        timeout=timeout_seconds,
        max_retries=0,
    )


def _standard_only(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned = []
    for message in messages:
        m = {k: v for k, v in message.items() if k in STANDARD_FIELDS}
        if "tool_calls" in m:
            m["tool_calls"] = [
                {"id": tc["id"], "type": "function", "function": tc["function"]} for tc in m["tool_calls"]
            ]
        cleaned.append(m)
    return cleaned
