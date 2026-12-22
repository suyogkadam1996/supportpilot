"""The web API: the "front door" other apps use to talk to SupportPilot.

WHY AN API (and not just a script)
In a company, the agent is called by other systems: the website's chat widget, the email
system, a mobile app. They all speak HTTP. FastAPI also gives you a free test page at /docs
where you can try every endpoint in the browser, no code needed.

HOW SIGN-IN WORKS HERE (Part 10)
  1. POST /auth/login with email + password  ->  you get an access token
  2. Send it with every request:  Authorization: Bearer <token>
     (on /docs: click "Authorize" and paste the token)
  3. The server reads WHO you are from the token. Requests no longer contain a customer email,
     so nobody can ask for someone else's data by typing their address.

Run it:   python -m uvicorn app.main:app --reload
Then open the forwarded port 8000 and add /docs to the URL.
"""

from functools import lru_cache

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app import auth, memory
from app.config import get_settings
from app.db import get_connection
from app.llm import LLMRouter, LLMUnavailableError
from app.pipeline import end_conversation, handle_message
from app.rag import FastEmbedEmbedder

app = FastAPI(
    title="SupportPilot",
    description="Agentic customer support for ShopEase: order tools, policy search with citations, "
    "answer checking, ticket triage, customer memory. Sign in with POST /auth/login, then Authorize.",
    version="1.0.0",
)


# WHY Pydantic models: they check the incoming data automatically (missing fields, wrong types)
# and document the API at /docs. Bad requests are rejected before they reach the agent.
class ChatMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str


class LoginRequest(BaseModel):
    email: str = Field(examples=["anna@example.com"])
    password: str = Field(examples=["shopease-demo"])


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    name: str


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000, examples=["Where is my knife set?"])
    history: list[ChatMessage] = []  # earlier turns of this conversation (short-term memory)


class ChatResponse(BaseModel):
    reply: str
    handed_off: bool
    provider: str | None  # which AI provider answered (useful for debugging)
    answer_checked: bool  # did the reply checker review this answer?
    answer_approved: bool | None  # its verdict (None = no check needed)
    tickets: list[dict]  # tickets created and sorted in this turn (draft replies stay internal)
    tool_calls: list[dict]


class EndConversationRequest(BaseModel):
    history: list[ChatMessage]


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


# ---------------------------------------------------------------------------
# Who is calling? FastAPI runs these "dependencies" before the endpoint itself.
# ---------------------------------------------------------------------------
bearer = HTTPBearer(auto_error=False)


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> auth.User:
    user = auth.read_token(credentials.credentials) if credentials else None
    if user is None:
        # 401 = "we don't know who you are": missing, expired or edited token.
        raise HTTPException(status_code=401, detail="Sign in first (POST /auth/login), then send the token.")
    return user


def current_customer(user: auth.User = Depends(current_user)) -> auth.User:
    if user.role != "customer":
        # 403 = "we know who you are, but this isn't for you". Staff use the review tools and MCP.
        raise HTTPException(status_code=403, detail="This endpoint is for customers.")
    return user


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/health")
def health() -> dict:
    """WHY: every service has a health check so hosting platforms and monitors know it is alive."""
    return {"status": "ok", "providers": [p.name for p in get_settings().providers]}


@app.post("/auth/login", response_model=LoginResponse)
def login(request: LoginRequest) -> LoginResponse:
    with get_connection() as conn:
        user = auth.authenticate(conn, request.email, request.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Wrong email or password.")
    return LoginResponse(access_token=auth.create_token(user), role=user.role, name=user.name)


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest, user: auth.User = Depends(current_customer)) -> ChatResponse:
    try:
        router = get_router()
    except LLMUnavailableError as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    with get_connection() as conn:
        # The customer comes from the TOKEN, never from the request body.
        result = handle_message(
            conn, router, get_embedder(), user.email, request.message,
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


@app.post("/conversations/end")
def conversation_end(request: EndConversationRequest, user: auth.User = Depends(current_customer)) -> dict:
    """Call when a chat is closed. Saves what is worth remembering about the customer.

    WHY a separate call: memory is written once per conversation, not after every message.
    In production this would run in the background (a queue), so the customer never waits for it.
    """
    with get_connection() as conn:
        update = end_conversation(conn, get_router(), user.email, [m.model_dump() for m in request.history])
    return update.model_dump()


@app.get("/me/memory")
def my_memory(user: auth.User = Depends(current_customer)) -> dict:
    """What SupportPilot remembers about the signed-in customer, and their open tickets."""
    with get_connection() as conn:
        memory.ensure_schema(conn)
        return memory.load_context(conn, user.email)
