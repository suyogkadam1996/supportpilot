"""Settings for the app, read from environment variables (Codespaces secrets or a .env file).

WHY: Code should not contain keys, URLs or model names. They change between your codespace,
CI and production, and keys are secrets. Reading them from the environment is the standard
"12-factor app" practice used in almost every company.

WHY A LIST OF PROVIDERS (Part 5)
On day one, Gemini's free tier kept answering "503 busy" or not answering at all. Real systems
never depend on one AI provider: they keep a backup and switch automatically. See
docs/decisions/0002-groq-first-with-fallback.md.
"""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

# Load a .env file if one exists. Real environment variables (Codespaces secrets) win.
load_dotenv(override=False)


@dataclass(frozen=True)
class Provider:
    """One AI provider: where it is, which model to use, and the key that opens it."""

    name: str
    base_url: str
    model: str
    api_key: str
    # A gateway needs more time: it may try several AI models before it answers.
    timeout_seconds: float | None = None  # None = use the normal timeout


# Every provider here speaks the OpenAI format, so the same code works with all of them.
#                 name      address                                                     default model             secret name(s) for the key
KNOWN_PROVIDERS = {
    "groq":   ("https://api.groq.com/openai/v1",                          "openai/gpt-oss-20b",     ["GROQ_API_KEY"]),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "gemini-3.5-flash-lite", ["GEMINI_API_KEY", "LLM_API_KEY"]),
}

# Order to try them in. Change with a secret called LLM_PROVIDERS, e.g. "gemini,groq".
DEFAULT_ORDER = "groq,gemini"


@dataclass(frozen=True)
class Settings:
    providers: list[Provider]
    llm_timeout_seconds: float
    database_url: str


def get_settings() -> Settings:
    return Settings(
        providers=_load_providers(),
        # WHY a timeout: without one, a silent provider makes the chatbot wait for minutes
        # (that is what froze your first chat). After this many seconds we move to the backup.
        llm_timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "20")),
        database_url=os.getenv(
            "DATABASE_URL", "postgresql://supportpilot:supportpilot@db:5432/supportpilot"
        ),
    )


# Our own AI gateway (https://github.com/suyogkadam1996/sentinel-llm-gateway).
GATEWAY = "sentinel"
GATEWAY_TIMEOUT_SECONDS = 50


def _load_gateway() -> Provider | None:
    """The gateway, if SENTINEL_URL and SENTINEL_API_KEY are set."""
    url, key = os.getenv("SENTINEL_URL", "").strip(), os.getenv("SENTINEL_API_KEY", "").strip()
    if not url or not key:
        return None
    return Provider(
        name=GATEWAY, base_url=url, model=os.getenv("SENTINEL_MODEL", "auto"), api_key=key,
        timeout_seconds=GATEWAY_TIMEOUT_SECONDS,
    )


def _load_providers() -> list[Provider]:
    # WHY the gateway is the ONLY provider when it is used: it hides private details, refuses attacks
    # and limits costs. A direct backup would go around all of that at the worst moment.
    # The gateway has its own backups. See docs/decisions/0009-ai-gateway.md.
    gateway = _load_gateway()
    if gateway:
        return [gateway]

    providers = []
    for name in os.getenv("LLM_PROVIDERS", DEFAULT_ORDER).split(","):
        name = name.strip().lower()
        if name not in KNOWN_PROVIDERS:
            continue
        base_url, default_model, key_names = KNOWN_PROVIDERS[name]
        api_key = next((os.environ[k] for k in key_names if os.getenv(k)), "")
        if not api_key:
            continue  # WHY skip: a provider without a key can't work, so don't even try it.
        model = os.getenv(f"{name.upper()}_MODEL", default_model)  # e.g. GROQ_MODEL
        providers.append(Provider(name=name, base_url=base_url, model=model, api_key=api_key))
    return providers
