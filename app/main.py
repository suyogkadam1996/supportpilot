"""The web API: the "front door" other apps use to talk to SupportPilot.

WHY AN API (and not just a script)
In a company, the agent is called by other systems: the website's chat widget, the email
system, a mobile app. They all speak HTTP. FastAPI also gives you a free test page at /docs
where you can try every endpoint in the browser, no code needed.

Run it:   python -m uvicorn app.main:app --reload
Then open the forwarded port 8000 and add /docs to the URL.
"""

from fastapi import FastAPI, HTTPException
from openai import OpenAI
from pydantic import BaseModel, Field

from app.agent import run_agent
from app.config import get_settings
from app.db import get_connection
from app.tools import make_tool_registry

app = FastAPI(
    title="SupportPilot",
    description="Agentic customer support for ShopEase (step 1: hand-written agent loop).",
    version="0.1.0",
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
    tool_calls: list[dict]


@app.get("/health")
def health() -> dict:
    """WHY: every service has a health check so hosting platforms and monitors know it is alive."""
    return {"status": "ok"}


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    settings = get_settings()
    if not settings.llm_api_key:
        raise HTTPException(status_code=500, detail="LLM_API_KEY is not set. See docs/steps/step-0-setup.md.")

    # WHY the OpenAI client for Gemini: Gemini (and Groq, and Ollama) accept the OpenAI format.
    # Switching provider = changing base_url, model and key in settings. No code changes.
    llm_client = OpenAI(base_url=settings.llm_base_url, api_key=settings.llm_api_key)

    with get_connection() as conn:
        tools = make_tool_registry(conn, request.customer_email)
        result = run_agent(
            user_message=request.message,
            tools=tools,
            llm_client=llm_client,
            model=settings.llm_model,
            history=[m.model_dump() for m in request.history],
        )

    return ChatResponse(reply=result.reply, handed_off=result.handed_off, tool_calls=result.tool_calls)
