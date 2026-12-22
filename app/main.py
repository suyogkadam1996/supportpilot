"""The web API: the "front door" other apps use to talk to SupportPilot.

WHY AN API (and not just a script)
In a company, the agent is called by other systems: the website's chat widget, the email
system, a mobile app. They all speak HTTP. FastAPI also gives you a free test page at /docs
where you can try every endpoint in the browser, no code needed.

Run it:   python -m uvicorn app.main:app --reload
Then open the forwarded port 8000 and add /docs to the URL.
"""

from functools import lru_cache

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db import get_connection
from app.llm import LLMRouter, LLMUnavailableError
from app.rag import FastEmbedEmbedder
from app import memory
from app.pipeline import end_conversation, handle_message

app = FastAPI(
    title="SupportPilot",
    description="Agentic customer support for ShopEase (agent loop, provider fallback, policy search with citations, answer checking, ticket triage, customer memory).",
    version="0.5.0",
)


# WHY Pydantic models: they check the incoming data automatically (missing fields, wrong types)
# and document the API at /docs. Bad requests are rejected before they reach the agent.
class ChatMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str


class ChatRequest(BaseModel):
    # TEMPORARY: the customer is identified by email in the request.
    # In step 6 this comes from a real login token, because anyone could type any email here.
    customer_email: str = Field(examples=["anna@example.com"])
    message: str = Field(min_length=1, max_length=2000, examples=["Where is my knife set?"])
    # Earlier turns, so the agent can follow the conversation. (Step 4 replaces this with memory.)
    history: list[ChatMessage] = []


class ChatResponse(BaseModel):
    reply: str
    handed_off: bool
    provider: str | None  # which AI provider answered (useful for debugging)
    answer_checked: bool  # did the reply checker review this answer?
    answer_approved: bool | None  # its verdict (None = no check needed)
    tickets: list[dict]  # tickets created and sorted in this turn (draft replies stay internal)
    tool_calls: list[dict]


@lru_cache
def get_router() -> LLMRouter:
    # WHY one shared router: it remembers which providers recently failed (the cooldown).
    # A new router per request would forget that and retry the broken provider every time.
    settings = get_settings()
    return LLMRouter(settings.providers, timeout_seconds=settings.llm_timeout_seconds)


@lru_cache
def get_embedder() -> FastEmbedEmbedder:
    # WHY shared: loading the embedding model takes a few seconds. Load it once, not per request.
    return FastEmbedEmbedder()


class EndConversationRequest(BaseModel):
    customer_email: str = Field(examples=["anna@example.com"])
    history: list[ChatMessage]


@app.post("/conversations/end")
def conversation_end(request: EndConversationRequest) -> dict:
    """Call when a chat is closed. Saves what is worth remembering about the customer.

    WHY a separate call: memory is written once per conversation, not after every message.
    In production this would run in the background (a queue), so the customer never waits for it.
    """
    with get_connection() as conn:
        update = end_conversation(conn, get_router(), request.customer_email,
                                  [m.model_dump() for m in request.history])
    return update.model_dump()


@app.get("/customers/{customer_email}/memory")
def customer_memory(customer_email: str) -> dict:
    """What SupportPilot remembers about a customer (temporary: no login yet, see the README)."""
    with get_connection() as conn:
        memory.ensure_schema(conn)
        return memory.load_context(conn, customer_email)


@app.get("/health")
def health() -> dict:
    """WHY: every service has a health check so hosting platforms and monitors know it is alive."""
    return {"status": "ok", "providers": [p.name for p in get_settings().providers]}


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    try:
        router = get_router()
    except LLMUnavailableError as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    with get_connection() as conn:
        # One function runs the whole journey: agent, answer check, ticket triage.
        result = handle_message(
            conn, router, get_embedder(), request.customer_email, request.message,
            history=[m.model_dump() for m in request.history],
        )

    return ChatResponse(
        reply=result.reply,
        handed_off=result.handed_off,
        provider=router.last_provider,
        answer_checked=result.check is not None,
        answer_approved=result.check.approved if result.check else None,
        tickets=[{"ticket_id": tid, **t.model_dump(exclude={"draft_reply"})} for tid, t in result.tickets.items()],
        tool_calls=result.tool_calls,
    )
