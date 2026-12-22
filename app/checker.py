"""The reply checker: a second look at the chatbot's answer before the customer sees it.

WHY THIS FILE EXISTS
The chatbot's instructions say "only use facts from the tool results", but instructions can be
ignored. So before a factual answer goes out, a separate, strict AI step compares the answer with
the evidence (the policy sections and order data the agent actually received) and asks:
"is every time frame, amount, status and rule in this answer backed by the evidence?"

  supported and confident  -> the answer is sent
  anything else            -> the answer is HELD BACK, and a human gets a ticket instead

This is the "when to hand off to a human" decision from the customer brief. Engineers call it a
guardrail, or "LLM-as-judge": one AI call checking another.

WHY "fail closed": if the checker itself can't run (AI down, broken JSON), we hold the answer back.
A slightly slower human reply is better than a confident wrong one about money or dates.
"""

import json
from typing import Any

from pydantic import BaseModel, Field

from app.structured import ask_for_json

MIN_CONFIDENCE = 0.7  # below this, a human checks the answer


class ReplyCheck(BaseModel):
    supported: bool
    unsupported_claims: list[str] = []
    confidence: float = Field(ge=0, le=1)

    @property
    def approved(self) -> bool:
        return self.supported and self.confidence >= MIN_CONFIDENCE


# Used when the checker fails: treated as "not approved", so a human takes over.
CHECK_FAILED = ReplyCheck(supported=False, unsupported_claims=["checker unavailable"], confidence=0.0)

CHECKER_PROMPT = """You are a strict reviewer for a customer support assistant.
You get the customer's question, the EVIDENCE the assistant received from its tools, and the assistant's
ANSWER. Check every factual claim in the ANSWER: time frames, amounts, prices, order statuses, carriers,
tracking numbers, and rules.

A claim is supported only if the EVIDENCE states it. Greetings, apologies, offers to help, and suggestions
to contact support are not factual claims.

Return ONLY a JSON object:
{"supported": true or false, "unsupported_claims": ["..."], "confidence": number from 0 to 1}
"""


def check_reply(llm_client: Any, question: str, answer: str, evidence: list[dict[str, Any]]) -> ReplyCheck:
    user_content = (
        f"QUESTION:\n{question}\n\n"
        f"EVIDENCE:\n{json.dumps(evidence, default=str, indent=1)}\n\n"
        f"ANSWER:\n{answer}"
    )
    result, _ok = ask_for_json(llm_client, ReplyCheck, CHECKER_PROMPT, user_content, CHECK_FAILED)
    return result


def evidence_from_trace(tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The facts the agent actually saw: each tool's name, what it asked, and what came back."""
    return [{"tool": t["name"], "arguments": t["arguments"], "result": t["result"]} for t in tool_calls]
