"""Settings for the app, read from environment variables.

WHY: Code should not contain keys, URLs or model names. They change between your codespace,
CI and production, and keys are secrets. Reading them from the environment (or a .env file)
is the standard "12-factor app" practice used in almost every company.
"""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

# Load a .env file if one exists. Real environment variables (e.g. Codespaces secrets) win.
load_dotenv(override=False)


@dataclass(frozen=True)
class Settings:
    llm_base_url: str
    llm_model: str
    llm_api_key: str
    database_url: str


def get_settings() -> Settings:
    return Settings(
        # Default: Gemini's OpenAI-compatible endpoint. Change these to use Groq, OpenAI, or Ollama.
        llm_base_url=os.getenv("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"),
        llm_model=os.getenv("LLM_MODEL", "gemini-3.8-flash"),
        # Accept GEMINI_API_KEY too, in case you named your secret that way.
        llm_api_key=os.getenv("LLM_API_KEY") or os.getenv("GEMINI_API_KEY", ""),
        database_url=os.getenv(
            "DATABASE_URL", "postgresql://supportpilot:supportpilot@db:5432/supportpilot"
        ),
    )
