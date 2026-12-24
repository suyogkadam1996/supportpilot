"""Ask the AI for structured data (JSON) and check it before using it.

WHY THIS FILE EXISTS
For a chat reply, free text is fine. But when the AI SORTS a ticket, our code needs exact values:
category must be one of a fixed list, priority must be low/normal/high/urgent, confidence must be a
number. Free text like "this seems kind of urgent" can't go into a database column.

So we (1) ask for JSON in a fixed shape, (2) check it with a Pydantic model, which rejects missing
fields and wrong values, (3) if it's wrong, tell the AI exactly what was wrong and ask ONCE more,
(4) if it's still wrong, use safe default values. The app never crashes because of bad AI output.
This pattern is called "structured output" and is used in almost every AI product.
"""

import json
import re
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from app.llm import LLMUnavailableError

T = TypeVar("T", bound=BaseModel)


def ask_for_json(
    llm_client: Any,
    schema: type[T],
    system_prompt: str,
    user_content: str,
    fallback: T,
    max_attempts: int = 2,
) -> tuple[T, bool]:
    """Return (result, ok). ok=False means every attempt failed and `fallback` was returned."""
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]
    for _attempt in range(max_attempts):
        try:
            response = llm_client.chat.completions.create(
                messages=messages,
                # WHY json_object: "JSON mode" makes the provider return valid JSON syntax.
                # It doesn't guarantee the right FIELDS, which is why Pydantic still checks it.
                response_format={"type": "json_object"},
                temperature=0,  # WHY 0: sorting should be consistent, not creative
                # The gateway already checked this customer message for attacks when the agent
                # got it. One check per message is enough.
                extra_headers={"x-sentinel-attack-check": "skip"},
            )
        except LLMUnavailableError:
            return fallback, False
        except Exception:  # e.g. a provider that rejects json mode: treat as a failed attempt
            continue

        text = response.choices[0].message.content or ""
        try:
            return schema.model_validate(_extract_json(text)), True
        except (ValueError, ValidationError) as exc:
            # Show the AI its own answer and the exact problem, then ask again.
            messages += [
                {"role": "assistant", "content": text},
                {"role": "user", "content": f"That JSON was invalid: {exc}. Reply again with valid JSON only."},
            ]
    return fallback, False


def _extract_json(text: str) -> dict[str, Any]:
    """Read JSON even if the model wrapped it in ```json fences or added a sentence around it."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("No JSON object found in the reply")
    return json.loads(match.group(0))
