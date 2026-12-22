"""SupportPilot web app: customer chat and the support team's review page.

WHY THIS FILE EXISTS
Until now, SupportPilot could only be used from a terminal. A web page lets anyone (a customer, a
support colleague, a recruiter) try it in a browser. It's built with Streamlit, a Python library that
turns a script into a web page, so no HTML or JavaScript is needed.

It uses the SAME pipeline as the API and the terminal chat (app/pipeline.py), so it behaves the same.

Two views, chosen by the role in the signed-in account:
  customer  chat with SupportPilot; "behind the scenes" shows the tools, the answer check and tickets
  staff     the review queue: approve, edit or reject the AI's draft replies

Run:  streamlit run ui/app.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # so "import app" works

import os  # noqa: E402

import streamlit as st  # noqa: E402

# WHY: on Streamlit Community Cloud, settings (API keys, database address) are entered as "secrets".
# The rest of the app reads settings from environment variables, so copy the secrets there once.
# In Codespaces there are no Streamlit secrets, and this does nothing.
try:
    for _key, _value in st.secrets.items():
        if isinstance(_value, str):
            os.environ.setdefault(_key, _value)
except Exception:
    pass

from app import auth, memory, review  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import get_connection  # noqa: E402
from app.llm import LLMRouter  # noqa: E402
from app import pipeline  # noqa: E402
from app.rag import FastEmbedEmbedder  # noqa: E402

# WHY a limit: the demo runs on free AI tiers. A cap per session stops one visitor (or a bot) from
# using up the whole day's quota for everyone.
MAX_MESSAGES_PER_SESSION = 20

st.set_page_config(page_title="SupportPilot", page_icon="💬", layout="centered")


@st.cache_resource  # WHY: create these once for the whole app, not on every click
def get_router() -> LLMRouter:
    settings = get_settings()
    return LLMRouter(settings.providers, timeout_seconds=settings.llm_timeout_seconds)


@st.cache_resource
def get_embedder() -> FastEmbedEmbedder:
    return FastEmbedEmbedder()


def init_state() -> None:
    st.session_state.setdefault("user", None)      # the signed-in auth.User
    st.session_state.setdefault("messages", [])    # this conversation (short-term memory)
    st.session_state.setdefault("details", {})     # behind-the-scenes info per assistant message
    st.session_state.setdefault("sent", 0)


# ---------------------------------------------------------------------------
# Sign-in
# ---------------------------------------------------------------------------
def login_page() -> None:
    st.title("SupportPilot")
    st.write(
        "An AI support agent for **ShopEase**, a fictional online home and kitchen shop. It answers "
        "order and policy questions from live data, checks its answers before sending them, and hands "
        "anything else to a person with a sorted ticket and a draft reply."
    )
    with st.expander("Demo accounts"):
        st.markdown(
            "All data is synthetic. Password for every account: `shopease-demo`\n\n"
            "| Account | Role |\n|---|---|\n"
            "| anna@example.com | customer |\n| ravi@example.com | customer |\n"
            "| lucia@example.com | customer |\n| agent@shopease.example | support team |"
        )
    with st.form("login"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in")
    if submitted:
        with get_connection() as conn:
            user = auth.authenticate(conn, email, password)
        if user is None:
            st.error("Wrong email or password.")
        else:
            st.session_state.user = user
            st.rerun()


def sign_out() -> None:
    save_memory()
    for key in ("user", "messages", "details", "sent"):
        st.session_state.pop(key, None)


def save_memory() -> list[str]:
    """End the conversation: store what is worth remembering (customers only)."""
    user, history = st.session_state.get("user"), st.session_state.get("messages", [])
    if not user or user.role != "customer" or not history:
        return []
    with get_connection() as conn:
        update = pipeline.end_conversation(conn, get_router(), user.email, history)
    st.session_state.messages, st.session_state.details = [], {}
    return [m.content for m in update.add]


# ---------------------------------------------------------------------------
# Customer view
# ---------------------------------------------------------------------------
def customer_page(user: auth.User) -> None:
    st.title(f"Hi {user.name.split()[0]}, how can we help?")
    st.caption("Try: *Where is my knife set?* · *How long do refunds take?* · *My pan arrived cracked*")

    with st.sidebar:
        st.subheader("What SupportPilot remembers")
        with get_connection() as conn:
            memory.ensure_schema(conn)
            context = memory.load_context(conn, user.email)
        if not context["memories"] and not context["open_tickets"]:
            st.write("Nothing yet.")
        for m in context["memories"]:
            st.write(f"• {m['content']}")
        for t in context["open_tickets"]:
            st.write(f"• Open ticket #{t['id']}: {t['subject']}")
        if st.button("End conversation and save memory"):
            saved = save_memory()
            st.success("Saved: " + "; ".join(saved) if saved else "Conversation ended. Nothing new to remember.")

    for i, message in enumerate(st.session_state.messages):
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if i in st.session_state.details:
                show_details(st.session_state.details[i])

    if st.session_state.sent >= MAX_MESSAGES_PER_SESSION:
        st.info("This demo allows 20 messages per session. Sign out and in again to start a new one.")
        return

    question = st.chat_input("Type your message")
    if question:
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                with get_connection() as conn:
                    turn = pipeline.handle_message(
                        conn, get_router(), get_embedder(), user.email, question,
                        history=st.session_state.messages,
                    )
            st.markdown(turn.reply)
            details = {
                "tools": [(c["name"], c["arguments"]) for c in turn.tool_calls],
                "check": None if turn.check is None else {
                    "approved": turn.check.approved, "confidence": turn.check.confidence,
                    "unsupported": turn.check.unsupported_claims, "held_back": turn.held_back_answer,
                },
                "tickets": {tid: f"{t.category} · {t.priority} · mood: {t.sentiment}" for tid, t in turn.tickets.items()},
                "provider": get_router().last_provider,
            }
            show_details(details)
        st.session_state.messages += [{"role": "user", "content": question}, {"role": "assistant", "content": turn.reply}]
        st.session_state.details[len(st.session_state.messages) - 1] = details
        st.session_state.sent += 1


def show_details(details: dict) -> None:
    """The "glass box": how this answer was produced. Useful for demos, debugging and trust."""
    with st.expander("Behind the scenes"):
        if details["tools"]:
            for name, args in details["tools"]:
                st.write(f"🔧 `{name}` {args}")
        else:
            st.write("No tools needed.")
        check = details["check"]
        if check is None:
            st.write("Answer check: not needed (no facts used).")
        elif check["approved"]:
            st.write(f"✅ Answer check: approved (confidence {check['confidence']:.2f})")
        else:
            st.write(f"⛔ Answer check: held back. Unsupported: {', '.join(check['unsupported'])}")
            st.write(f"Answer that was **not** sent: _{check['held_back']}_")
        for ticket_id, summary in details["tickets"].items():
            st.write(f"🎫 Ticket #{ticket_id}: {summary}")
        st.caption(f"Answered by: {details['provider']}")


# ---------------------------------------------------------------------------
# Support team view
# ---------------------------------------------------------------------------
def staff_page(user: auth.User) -> None:
    st.title("Review queue")
    st.caption("Drafts are never sent until a person approves them. Most urgent first.")
    with get_connection() as conn:
        stats = review.draft_stats(conn)
        tickets = review.list_pending(conn)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Waiting", stats.get("pending", 0))
    c2.metric("Approved as written", stats.get("approved", 0))
    c3.metric("Edited", stats.get("edited", 0))
    c4.metric("Rejected", stats.get("rejected", 0))

    if not tickets:
        st.success("No drafts waiting for review.")
        return

    for t in tickets:
        confidence = t["triage_confidence"] or 0
        header = f"#{t['id']} · {t['priority'].upper()} · {t['category']} · {t['email']}"
        with st.expander(header, expanded=t is tickets[0]):
            st.write(f"**Summary:** {t['summary']}")
            st.write(f"**Customer mood:** {t['sentiment']} · **Order:** {t['order_id'] or '-'}")
            st.write(f"**AI confidence:** {confidence:.2f}" + ("  ⚠️ read carefully" if confidence < 0.7 else ""))
            st.write(f"**Based on:** {', '.join(t['draft_sources'] or []) or 'no policy sections'}")
            text = st.text_area("Draft reply", t["draft_reply"], key=f"draft-{t['id']}", height=160)
            a, b, c = st.columns(3)
            decision = None
            if a.button("Approve and send", key=f"approve-{t['id']}"):
                decision = "approved" if text.strip() == (t["draft_reply"] or "").strip() else "edited"
            if b.button("Reject", key=f"reject-{t['id']}"):
                decision = "rejected"
            if decision:
                with get_connection() as conn:
                    review.finish(conn, t["id"], decision, None if decision == "rejected" else text)
                st.rerun()
            c.caption("Edit the text, then approve to send your version.")


# ---------------------------------------------------------------------------
def main() -> None:
    init_state()
    user = st.session_state.user
    if user is None:
        login_page()
        return
    with st.sidebar:
        st.write(f"Signed in as **{user.name}** ({'support team' if user.role == 'staff' else 'customer'})")
        if st.button("Sign out"):
            sign_out()
            st.rerun()
    if user.role == "staff":
        staff_page(user)
    else:
        customer_page(user)


main()
