"""SupportPilot web app: customer chat and the support team's review page.

WHY THIS FILE EXISTS
Until now, SupportPilot could only be used from a terminal. A web page lets anyone (a customer, a
support colleague, a recruiter) try it in a browser. It's built with Streamlit, a Python library that
turns a script into a web page, so no HTML or JavaScript is needed.

It uses the SAME pipeline as the API and the terminal chat (app/pipeline.py), so it behaves the same.

Two views, chosen by the role in the signed-in account:
  customer  chat with SupportPilot; "behind the scenes" shows the tools, the answer check and tickets
  staff     the review queue: approve, edit or reject the AI's draft replies

DEMO HELPERS (DEMO_MODE)
The sign-in page shows the sample accounts, the chat offers example questions, and a "behind the
scenes" panel explains each answer. DEMO_MODE=false removes these and leaves the normal experience.

CONVERSATION FLOW
After each answer, if the customer stays quiet for a few seconds, the assistant asks whether there's
anything else. "Yes" invites another question; "No, end the chat" closes the conversation politely and
saves what is worth remembering (customer memory), just like a human agent would wrap up.

Run:  streamlit run ui/app.py
"""

import sys
import time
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

from app import auth, memory, pipeline, review  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import get_connection  # noqa: E402
from app.llm import LLMRouter  # noqa: E402
from app.rag import FastEmbedEmbedder  # noqa: E402

DEMO_MODE = os.getenv("DEMO_MODE", "true").strip().lower() not in ("false", "0", "no")

# WHY a limit: the demo runs on free AI tiers. A cap per session stops one visitor (or a bot) from
# using up the whole day's quota for everyone.
MAX_MESSAGES_PER_SESSION = 20

# WHY 6 seconds: long enough to read a short answer, short enough that the visitor isn't left wondering
# what to do next. Real chat widgets use the same "anything else?" pattern.
IDLE_SECONDS = 6
FOLLOW_UP_QUESTION = "Is there anything else we can help you with?"

DEMO_PASSWORD = "shopease-demo"  # published on purpose: all demo data is synthetic
DEMO_ACCOUNTS = [
    ("anna@example.com", "Customer", "Anna Schmidt: chat about her orders and the shop's policies", "Sign in as Anna"),
    ("agent@shopease.example", "Support team", "Sam: review and approve the AI's draft replies", "Sign in as Sam"),
]

# Example questions, each showing off a different part of the system.
EXAMPLES = [
    ("📦 Where is my knife set?", "Looks up the order with a tool"),
    ("↩️ How long do refunds take?", "Answers from the shop's policy, with the source"),
    ("💥 My pan arrived cracked!", "Creates a ticket for a person"),
    ("💳 I was charged twice for my knife set order", "Creates an urgent ticket"),
]

st.set_page_config(page_title="SupportPilot", page_icon="💬", layout="centered")


@st.cache_resource  # WHY: create these once for the whole app, not on every click
def get_router() -> LLMRouter:
    settings = get_settings()
    return LLMRouter(settings.providers, timeout_seconds=settings.llm_timeout_seconds)


@st.cache_resource
def get_embedder() -> FastEmbedEmbedder:
    return FastEmbedEmbedder()


def init_state() -> None:
    st.session_state.setdefault("user", None)          # the signed-in auth.User
    st.session_state.setdefault("messages", [])        # this conversation (short-term memory)
    st.session_state.setdefault("details", {})         # behind-the-scenes info per assistant message
    st.session_state.setdefault("sent", 0)
    st.session_state.setdefault("tickets_made", [])    # tickets created in this visit
    st.session_state.setdefault("flash", None)         # a one-time message to show after a page reload
    st.session_state.setdefault("last_answer_at", None)  # when the assistant last answered
    st.session_state.setdefault("follow_up", "none")   # none -> asked -> answered
    st.session_state.setdefault("chat_ended", False)


def sign_in(email: str, password: str) -> bool:
    with get_connection() as conn:
        user = auth.authenticate(conn, email, password)
    if user is None:
        return False
    st.session_state.user = user
    return True


def reset_conversation() -> None:
    st.session_state.messages, st.session_state.details = [], {}
    st.session_state.sent = 0
    st.session_state.last_answer_at = None
    st.session_state.follow_up = "none"
    st.session_state.chat_ended = False


def switch_to(email: str) -> None:
    """Switch between the sample customer and the sample colleague (demo only)."""
    save_memory()
    tickets = st.session_state.get("tickets_made", [])
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    init_state()
    st.session_state.tickets_made = tickets
    if not sign_in(email, DEMO_PASSWORD):
        st.session_state.flash = ("error", "The sample account isn't available. Please sign in manually.")


# ---------------------------------------------------------------------------
# Sign-in page
# ---------------------------------------------------------------------------
def login_page() -> None:
    st.title("SupportPilot")
    st.write(
        "An AI support agent for **ShopEase**, a fictional online home and kitchen shop. It answers "
        "order and policy questions from live data, checks its answers before sending them, and hands "
        "anything else to a person with a sorted ticket and a draft reply that a human approves."
    )

    if DEMO_MODE:
        with st.container(border=True):
            st.markdown(f"**Demo accounts**: sample data only. The password for both is `{DEMO_PASSWORD}`.")
            for email, role, what, button in DEMO_ACCOUNTS:
                left, right = st.columns([3, 1])
                left.markdown(f"**{role}:** `{email}`  \n{what}")
                if right.button(button, key=f"demo-{email}", type="primary", use_container_width=True):
                    if sign_in(email, DEMO_PASSWORD):
                        st.rerun()
                    st.error("This sample account isn't available. Please use the form below.")
            st.caption("Tip: start as the customer and report a problem, then see it as the support team.")

    st.subheader("Sign in" if not DEMO_MODE else "Or sign in with an email and password")
    with st.form("login"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in")
    if submitted:
        if sign_in(email, password):
            st.rerun()
        st.error("Wrong email or password.")
    if DEMO_MODE:
        st.caption("Other sample customers: ravi@example.com, lucia@example.com (same password).")


def sign_out() -> None:
    save_memory()
    for key in list(st.session_state.keys()):
        del st.session_state[key]


def save_memory() -> list[str]:
    """End the conversation: store what is worth remembering (customers only)."""
    user = st.session_state.get("user")
    history = [m for m in st.session_state.get("messages", []) if not m.get("ui_only")]
    if not user or user.role != "customer" or not history or st.session_state.get("memory_saved"):
        return []
    with get_connection() as conn:
        update = pipeline.end_conversation(conn, get_router(), user.email, history)
    st.session_state.memory_saved = True
    return [m.content for m in update.add]


# ---------------------------------------------------------------------------
# Customer view
# ---------------------------------------------------------------------------
def customer_page(user: auth.User) -> None:
    first_name = user.name.split()[0]
    st.title(f"Hi {first_name}, how can we help?")

    with st.sidebar:
        st.subheader("What SupportPilot remembers" if DEMO_MODE else "Your open requests")
        with get_connection() as conn:
            memory.ensure_schema(conn)
            context = memory.load_context(conn, user.email)
        memories = context["memories"] if DEMO_MODE else []
        if not memories and not context["open_tickets"]:
            st.write("Nothing yet.")
        for m in memories:
            st.write(f"• {m['content']}")
        for t in context["open_tickets"]:
            st.write(f"• Open ticket #{t['id']}: {t['subject']}")

    if DEMO_MODE and st.session_state.tickets_made:
        st.success(
            "A ticket was created and sorted, with a **draft reply** for the support team. "
            "Nothing is sent to the customer until a person approves it."
        )
        if st.button("See it as the support team →", type="primary"):
            switch_to(DEMO_ACCOUNTS[1][0])
            st.rerun()

    for i, message in enumerate(st.session_state.messages):
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if i in st.session_state.details:
                show_details(st.session_state.details[i])

    # --- the conversation has ended ---
    if st.session_state.chat_ended:
        st.chat_input("This conversation has ended", disabled=True)
        if st.button("Start a new conversation", type="primary"):
            reset_conversation()
            st.session_state.memory_saved = False
            st.rerun()
        return

    if st.session_state.sent >= MAX_MESSAGES_PER_SESSION:
        st.info("This demo allows 20 messages per session. Sign out and in again to start a new one.")
        return

    question = None

    # --- "anything else?" follow-up ---
    check_idle()
    if st.session_state.follow_up == "asked":
        yes, no = st.columns(2)
        if yes.button("Yes, I have another question", use_container_width=True):
            st.session_state.follow_up = "answered"
            add_ui_message("Of course! Type your question below" + (", or pick one of these:" if DEMO_MODE else "."))
            st.session_state.show_examples = True
            st.rerun()
        if no.button("No, end the chat", use_container_width=True):
            end_chat(first_name)
            st.rerun()

    # --- example questions (demo helper) ---
    if DEMO_MODE and (not st.session_state.messages or st.session_state.get("show_examples")):
        if not st.session_state.messages:
            st.write("**Example questions** to get you started, or type your own below:")
        cols = st.columns(2)
        for n, (label, hint) in enumerate(EXAMPLES):
            with cols[n % 2]:
                if st.button(label, key=f"example-{n}", help=hint, use_container_width=True):
                    question = label.split(" ", 1)[1]  # drop the emoji
                st.caption(hint)

    typed = st.chat_input("Type your message")
    question = question or typed
    if question:
        ask(user, question)
    elif st.session_state.follow_up == "none" and st.session_state.last_answer_at:
        idle_timer()


def add_ui_message(text: str) -> None:
    """An assistant line that is part of the chat window but not of the AI conversation."""
    st.session_state.messages.append({"role": "assistant", "content": text, "ui_only": True})


def check_idle() -> None:
    """Ask "anything else?" once the customer has been quiet for IDLE_SECONDS after an answer."""
    s = st.session_state
    if s.follow_up == "none" and s.last_answer_at and time.time() - s.last_answer_at >= IDLE_SECONDS:
        s.follow_up = "asked"
        add_ui_message(FOLLOW_UP_QUESTION)
        st.rerun()


@st.fragment(run_every=1)
def idle_timer() -> None:
    """Checks the clock every second while the page is open.

    WHY a fragment: a normal Streamlit page only reruns when the visitor clicks or types. A fragment
    with run_every reruns on its own, so the follow-up can appear while the visitor just reads.
    """
    check_idle()


def end_chat(first_name: str) -> None:
    add_ui_message(f"Thank you for contacting ShopEase support, {first_name}. Have a great day! 👋")
    st.session_state.chat_ended = True
    st.session_state.follow_up = "answered"
    save_memory()  # the conversation is finished: keep what is worth remembering for next time


def ask(user: auth.User, question: str) -> None:
    st.session_state.show_examples = False
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("Thinking... (the first answer after a quiet period can take a little longer)"):
            history = [m for m in st.session_state.messages if not m.get("ui_only")]
            with get_connection() as conn:
                turn = pipeline.handle_message(
                    conn, get_router(), get_embedder(), user.email, question, history=history,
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
    st.session_state.memory_saved = False
    st.session_state.follow_up = "none"
    st.session_state.last_answer_at = time.time()
    if turn.tickets:
        st.session_state.tickets_made += list(turn.tickets)
    st.rerun()  # redraw the page: ticket banner, and the timer for the follow-up question


def show_details(details: dict) -> None:
    """The "glass box": how this answer was produced. Useful for demos, debugging and trust."""
    if not DEMO_MODE:
        return
    with st.expander("Behind the scenes"):
        if details["tools"]:
            for name, args in details["tools"]:
                st.write(f"🔧 Tool used: `{name}` {args}")
        else:
            st.write("No tools needed.")
        check = details["check"]
        if check is None:
            st.write("Answer check: not needed (no facts used).")
        elif check["approved"]:
            st.write(f"✅ Answer check: every fact is backed by the data (confidence {check['confidence']:.2f})")
        else:
            st.write(f"⛔ Answer check: held back. Unsupported: {', '.join(check['unsupported'])}")
            st.write(f"Answer that was **not** sent: _{check['held_back']}_")
        for ticket_id, summary in details["tickets"].items():
            st.write(f"🎫 Ticket #{ticket_id} created: {summary}")
        st.caption(f"Answered by: {details['provider']}")


# ---------------------------------------------------------------------------
# Support team view
# ---------------------------------------------------------------------------
def staff_page(user: auth.User) -> None:
    st.title("Review queue")
    st.caption("Drafts are never sent until a person approves them. Most urgent first.")

    if st.session_state.flash:
        kind, text = st.session_state.flash
        getattr(st, kind)(text)
        st.session_state.flash = None

    with get_connection() as conn:
        stats = review.draft_stats(conn)
        tickets = review.list_pending(conn)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Waiting", stats.get("pending", 0))
    c2.metric("Approved as written", stats.get("approved", 0))
    c3.metric("Edited", stats.get("edited", 0))
    c4.metric("Rejected", stats.get("rejected", 0))

    if not tickets:
        st.info("No drafts waiting for review." + (
            " Sign in as the customer and report a problem, for example *My pan arrived cracked!*" if DEMO_MODE else ""))
        return

    mine = [t for t in tickets if t["id"] in st.session_state.tickets_made] if DEMO_MODE else []
    if mine:
        st.write("**Your ticket is at the top (⭐).** Read the AI's draft, change it if you like, then approve or reject it.")

    ordered = mine + [t for t in tickets if t not in mine]
    for t in ordered:
        confidence = t["triage_confidence"] or 0
        own = " · ⭐ yours" if t in mine else ""
        header = f"#{t['id']} · {t['priority'].upper()} · {t['category']} · {t['email']}{own}"
        with st.expander(header, expanded=t is ordered[0]):
            st.write(f"**Summary:** {t['summary']}")
            st.write(f"**Customer mood:** {t['sentiment']} · **Order:** {t['order_id'] or '-'}")
            st.write(f"**AI confidence:** {confidence:.2f}" + ("  ⚠️ read carefully" if confidence < 0.7 else ""))
            st.write(f"**Based on policy:** {', '.join(t['draft_sources'] or []) or 'no policy sections'}")
            text = st.text_area("Draft reply (you can edit it)", t["draft_reply"], key=f"draft-{t['id']}", height=170)
            a, b = st.columns(2)
            decision = None
            if a.button("✅ Approve and send", key=f"approve-{t['id']}", type="primary", use_container_width=True):
                decision = "approved" if text.strip() == (t["draft_reply"] or "").strip() else "edited"
            if b.button("✖ Reject", key=f"reject-{t['id']}", use_container_width=True):
                decision = "rejected"
            if decision:
                with get_connection() as conn:
                    review.finish(conn, t["id"], decision, None if decision == "rejected" else text)
                st.session_state.flash = (
                    ("warning", f"Ticket #{t['id']} rejected: it stays open for a manual reply.")
                    if decision == "rejected" else
                    ("success", f"Ticket #{t['id']} {'edited and ' if decision == 'edited' else ''}sent to the customer (simulated).")
                )
                st.rerun()


# ---------------------------------------------------------------------------
def main() -> None:
    init_state()
    user = st.session_state.user
    if user is None:
        login_page()
        return
    with st.sidebar:
        st.write(f"Signed in as **{user.name}** ({'support team' if user.role == 'staff' else 'customer'})")
        if DEMO_MODE:
            other = DEMO_ACCOUNTS[0][0] if user.role == "staff" else DEMO_ACCOUNTS[1][0]
            label = "Switch to the customer (Anna)" if user.role == "staff" else "Switch to the support team"
            if st.button(label, key="sidebar-switch"):
                switch_to(other)
                st.rerun()
        if st.button("Sign out"):
            sign_out()
            st.rerun()
        st.divider()
    if user.role == "staff":
        staff_page(user)
    else:
        customer_page(user)


main()
