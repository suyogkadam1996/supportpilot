"""Tests for the agent loop, using a FAKE LLM.

WHY A FAKE LLM
Real LLM calls are slow, cost quota, and give slightly different answers each time.
For testing the LOOP (does it run tools, pass results back, stop at the limit?) we replay
scripted model responses. This runs in CI on every push, for free, in under a second.
Answer QUALITY is tested separately later with a real model (evals, step 6).
"""

import json
from types import SimpleNamespace

from openai.types.chat import ChatCompletionMessage
from openai.types.chat.chat_completion_message_tool_call import (
    ChatCompletionMessageFunctionToolCall,
    Function,
)

from app.agent import MAX_STEPS, execute_tool, run_agent


# ---------- helpers that build fake model responses ----------
def _text(content: str):
    msg = ChatCompletionMessage(role="assistant", content=content)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


def _tool_call(name: str, args: dict, call_id: str = "call_1"):
    msg = ChatCompletionMessage(
        role="assistant",
        content=None,
        tool_calls=[
            ChatCompletionMessageFunctionToolCall(
                id=call_id, type="function", function=Function(name=name, arguments=json.dumps(args))
            )
        ],
    )
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


class FakeLLM:
    """Returns the scripted responses in order and records what it was sent."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self._responses.pop(0)


# ---------- the tests ----------
def test_answers_directly_without_tools():
    llm = FakeLLM([_text("Hi! How can I help?")])
    result = run_agent("hello", tools={}, llm_client=llm, model="fake")
    assert result.reply == "Hi! How can I help?"
    assert result.tool_calls == []
    assert result.handed_off is False


def test_runs_tool_and_sends_result_back():
    fake_tools = {"lookup_order": lambda order_id: {"id": order_id, "status": "shipped"}}
    llm = FakeLLM([
        _tool_call("lookup_order", {"order_id": "SE-1002"}),
        _text("Your order SE-1002 has shipped."),
    ])

    result = run_agent("where is SE-1002?", tools=fake_tools, llm_client=llm, model="fake")

    assert result.reply == "Your order SE-1002 has shipped."
    assert result.tool_calls[0]["name"] == "lookup_order"
    # The second model call must contain the tool result, linked to the right tool_call_id.
    tool_msg = llm.calls[1]["messages"][-1]
    assert tool_msg["role"] == "tool"
    assert tool_msg["tool_call_id"] == "call_1"
    assert json.loads(tool_msg["content"])["status"] == "shipped"


def test_creating_a_ticket_counts_as_handoff():
    fake_tools = {"create_ticket": lambda **kw: {"ticket_id": 1, "status": "open", "priority": "high"}}
    llm = FakeLLM([
        _tool_call("create_ticket", {"subject": "Damaged pan", "description": "Arrived cracked", "priority": "high"}),
        _text("I'm sorry! A colleague will contact you shortly."),
    ])
    result = run_agent("my pan arrived broken", tools=fake_tools, llm_client=llm, model="fake")
    assert result.handed_off is True


def test_stops_after_max_steps_and_hands_off():
    fake_tools = {"list_my_orders": lambda: {"orders": []}}
    llm = FakeLLM([_tool_call("list_my_orders", {}) for _ in range(MAX_STEPS)])
    result = run_agent("loop forever", tools=fake_tools, llm_client=llm, model="fake")
    assert result.handed_off is True
    assert len(llm.calls) == MAX_STEPS


def test_execute_tool_handles_bad_model_output():
    tools = {"lookup_order": lambda order_id: {"ok": True}}
    assert "error" in execute_tool("delete_database", "{}", tools)          # unknown tool
    assert "error" in execute_tool("lookup_order", "not json", tools)       # broken JSON
    assert "error" in execute_tool("lookup_order", '{"wrong": 1}', tools)   # wrong argument
    assert execute_tool("lookup_order", '{"order_id": "SE-1"}', tools) == {"ok": True}
