"""SupportPilot web app: customer chat, the support team's review page, and a guided demo tour.

WHY THIS FILE EXISTS
Until now, SupportPilot could only be used from a terminal. A web page lets anyone (a customer, a
support colleague, a recruiter) try it in a browser. It's built with Streamlit, a Python library that
turns a script into a web page, so no HTML or JavaScript is needed.

It uses the SAME pipeline as the API and the terminal chat (app/pipeline.py), so it behaves the same.

THE DEMO TOUR (DEMO_MODE)
This page is a PROTOTYPE that shows SupportPilot from both sides: what a customer sees, and what the
support team sees in their internal tool. Demo-only extras are clearly labelled as such, and can be
switched off with DEMO_MODE=false; the same app then shows only what a real customer or colleague would.
Visitors shouldn't have to read instructions or type passwords. So the start page has one-click
buttons for the two demo roles, the chat offers example questions to click, and once a ticket is
created a button takes the visitor to the support team's side to approve the AI's draft. One link
shows the whole journey: customer question, answer check, ticket, human approval.
The one-click buttons use the normal sign-in (same password check), just with the published demo
password, so there's no hidden way around authentication.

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

from app import auth, memory, pipeline, review  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import get_connection  # noqa: E402
from app.llm import LLMRouter  # noqa: E402
from app.rag import FastEmbedEmbedder  # noqa: E402

# WHY a limit: the demo runs on free AI tiers. A cap per session stops one visitor (or a bot) from
# using up the whole day's quota for everyone.
MAX_MESSAGES_PER_SESSION = 20

# WHY a switch: one-click accounts, example questions and the "behind the scenes" panel are for
# showing the prototype. A real deployment would turn them off and keep everything else the same.
DEMO_MODE = os.getenv("DEMO_MODE", "true").strip().lower() not in ("false", "0", "no")

DEMO_PASSWORD = "shopease-demo"  # published on purpose: all demo data is synthetic
DEMO_CUSTOMER = "anna@example.com"
DEMO_STAFF = "agent@shopease.example"

# Example questions, each showing off a different part of the system.
EXAMPLES = [
    ("📦 Where is my knife set?", "Looks up your order with a tool"),
    ("↩️ How long do refunds take?", "Answers from the shop's policy, with the source"),
    ("💥 My pan arrived cracked!", "Creates a ticket for a person"),
    ("💳 I was charged twice for my knife set order", "Marks the ticket urgent"),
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
    st.session_state.setdefault("tickets_made", [])    # tickets created in this visit (for the tour)
    st.session_state.setdefault("flash", None)         # a one-time message to show after a page reload


def demo_banner(view: str) -> None:
    """A clear label on every page saying this is a prototype, and which side the visitor is looking at."""
    if not DEMO_MODE:
        return
    if view == "customer":
        st.info(
            "🧪 **Prototype demo: the customer's view.** This is what a ShopEase shopper sees when they chat "
            "with support. You're using a sample account (Anna Schmidt) with fictional orders. Items marked "
            "**demo only** are here to show how the system works, and wouldn't appear for real customers."
        )
    else:
        st.info(
            "🧪 **Prototype demo: the support team's view.** This is the internal tool ShopEase's support staff "
            "would use. Customers never see this page. Here a person reviews the AI's draft replies before "
            "anything is sent."
        )


def sign_in(email: str, password: str) -> bool:
    with get_connection() as conn:
        user = auth.authenticate(conn, email, password)
    if user is None:
        return False
    st.session_state.user = user
    return True


def switch_to(email: str) -> None:
    """Change demo role (customer <-> support team), keeping the tour going."""
    save_memory()
    tickets = st.session_state.get("tickets_made", [])
    for key in ("user", "messages", "details", "sent"):
        st.session_state.pop(key, None)
    init_state()
    st.session_state.tickets_made = tickets
    if not sign_in(email, DEMO_PASSWORD):
        st.session_state.flash = ("error", "The demo account isn't available. Please sign in manually.")


# ---------------------------------------------------------------------------
# Start page
# ---------------------------------------------------------------------------
def login_page() -> None:
    st.title("SupportPilot")
    st.write(
        "An AI support agent for **ShopEase**, a fictional online home and kitchen shop. It answers "
        "order and policy questions from live data, checks its answers before sending them, and hands "
        "anything else to a person with a sorted ticket and a draft reply that a human approves."
    )
    if not DEMO_MODE:
        sign_in_form(expanded=True)
        return

    st.subheader("Prototype demo: see it from both sides")
    st.write(
        "A support system has two audiences: the **customers** who ask for help, and the **support team** who "
        "handle what the AI can't. This prototype lets you step into both roles with sample accounts. "
        "No sign-up needed; all names, orders and data are fictional."
    )

    left, right = st.columns(2)
    with left:
        st.markdown("**① The customer's view**  \nWhat a shopper sees: a support chat that answers questions "
                    "about their orders and the shop's policies.")
        if st.button("Open the customer view →", type="primary", use_container_width=True):
            if sign_in(DEMO_CUSTOMER, DEMO_PASSWORD):
                st.rerun()
            st.error("The demo account isn't available. Please sign in manually below.")
        st.caption("Signs you in as Anna Schmidt, a sample customer.")
    with right:
        st.markdown("**② The support team's view**  \nThe internal tool staff use to review the AI's draft "
                    "replies: approve, edit or reject.")
        if st.button("Open the support team view →", use_container_width=True):
            if sign_in(DEMO_STAFF, DEMO_PASSWORD):
                st.rerun()
            st.error("The demo account isn't available. Please sign in manually below.")
        st.caption("Signs you in as Sam, a sample support colleague.")
    st.caption("Suggested order: start with the customer view, report a problem, then follow it to the support team.")

    with st.expander("How it works behind the scenes"):
        st.markdown(
            "1. Your question goes to an AI agent that can **look up orders** and **search the shop's policies**.\n"
            "2. Before the answer is shown, a **second AI check** confirms every fact is backed by that data. "
            "Unsupported answers are held back.\n"
            "3. Anything that needs a person becomes a **ticket**: sorted by urgency, with a **draft reply**.\n"
            "4. A person on the support team **approves, edits or rejects** the draft. Nothing is sent automatically.\n"
            "5. SupportPilot **remembers** each customer between conversations."
        )

    with st.expander("Sign in with another sample account"):
        st.markdown(
            f"Password for every sample account: `{DEMO_PASSWORD}`\n\n"
            "Customers: anna@example.com, ravi@example.com, lucia@example.com · Support team: agent@shopease.example"
        )
        sign_in_form(expanded=False)


def sign_in_form(expanded: bool) -> None:
    """The normal sign-in form: the only way in when DEMO_MODE is off."""
    with st.form("login"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in")
    if submitted:
        if sign_in(email, password):
            st.rerun()
        st.error("Wrong email or password.")


def sign_out() -> None:
    save_memory()
    for key in ("user", "messages", "details", "sent", "tickets_made", "flash"):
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
    demo_banner("customer")
    st.title(f"Hi {user.name.split()[0]}, how can we help?")

    with st.sidebar:
        if DEMO_MODE:
            st.subheader("Demo only: what SupportPilot remembers about this customer")
            st.caption("Real customers wouldn't see this. It shows the long-term memory the AI uses.")
        else:
            st.subheader("Your open requests")
        with get_connection() as conn:
            memory.ensure_schema(conn)
            context = memory.load_context(conn, user.email)
        if not context["open_tickets"] and (not DEMO_MODE or not context["memories"]):
            st.write("Nothing yet.")
        for m in context["memories"] if DEMO_MODE else []:
            st.write(f"• {m['content']}")
        for t in context["open_tickets"]:
            st.write(f"• Open ticket #{t['id']}: {t['subject']}")
        if st.button("End conversation and save memory"):
            saved = save_memory()
            st.success("Saved: " + "; ".join(saved) if saved else "Conversation ended. Nothing new to remember.")

    # The tour's next step: once a ticket exists, show what the support team sees.
    if DEMO_MODE and st.session_state.tickets_made:
        st.success(
            "**Next step in the demo:** your message created a ticket for a person, sorted by urgency, with a "
            "**draft reply** written by the AI. See what the support team sees and approve it. "
            "(Nothing is sent to the customer until a person does.)"
        )
        if st.button("Switch to the support team's view →", type="primary"):
            switch_to(DEMO_STAFF)
            st.rerun()

    for i, message in enumerate(st.session_state.messages):
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if i in st.session_state.details:
                show_details(st.session_state.details[i])

    if st.session_state.sent >= MAX_MESSAGES_PER_SESSION:
        st.info("This demo allows 20 messages per session. Sign out and in again to start a new one.")
        return

    question = None
    if DEMO_MODE and not st.session_state.messages:
        st.markdown(
            "**Demo shortcuts.** A real customer would just type their question. To save you time, here are "
            "four examples that each show a different capability. Or type your own question below."
        )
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


def ask(user: auth.User, question: str) -> None:
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("Thinking... (the first answer after a quiet period can take a little longer)"):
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
        show_details(details, expanded=True)
    st.session_state.messages += [{"role": "user", "content": question}, {"role": "assistant", "content": turn.reply}]
    st.session_state.details[len(st.session_state.messages) - 1] = details
    st.session_state.sent += 1
    if turn.tickets:
        st.session_state.tickets_made += list(turn.tickets)
        st.rerun()  # show the "See it as the support team" step straight away


def show_details(details: dict, expanded: bool = False) -> None:
    """The "glass box": how this answer was produced. Useful for demos, debugging and trust."""
    if not DEMO_MODE:
        return
    with st.expander("Behind the scenes (demo only: how this answer was produced)", expanded=expanded):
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
    demo_banner("staff")
    st.title("Review queue")
    st.caption("The human side: drafts are never sent until a person approves them. Most urgent first.")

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
            " To create one, switch to the customer's view and report a problem, for example *My pan arrived cracked!*"
            if DEMO_MODE else ""))
        if DEMO_MODE and st.button("← Switch to the customer's view"):
            switch_to(DEMO_CUSTOMER)
            st.rerun()
        return

    mine = [t for t in tickets if t["id"] in st.session_state.tickets_made] if DEMO_MODE else []
    st.write(
        "**The ticket you created in the customer's view is at the top (⭐).** Read the AI's draft, change it "
        "if you like, then approve or reject it. Other tickets come from other demo visitors."
        if mine else "Open a ticket, read the AI's draft, change it if you like, then approve or reject it."
    )

    # The visitor's own tickets first, then the rest of the queue.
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
                    ("success", f"Ticket #{t['id']} {'edited and ' if decision == 'edited' else ''}sent to the customer "
                                "(simulated in this prototype)."
                                + (" That's the full journey: customer question → answer check → ticket → human approval."
                                   if DEMO_MODE else ""))
                )
                st.rerun()

    if DEMO_MODE and st.button("← Switch to the customer's view"):
        switch_to(DEMO_CUSTOMER)
        st.rerun()


# ---------------------------------------------------------------------------
def main() -> None:
    init_state()
    user = st.session_state.user
    if user is None:
        login_page()
        return
    with st.sidebar:
        if DEMO_MODE:
            view = "support team's view" if user.role == "staff" else "customer's view"
            st.markdown(f"🧪 **Prototype demo**  \nYou're in the **{view}** as {user.name}.")
            other = DEMO_CUSTOMER if user.role == "staff" else DEMO_STAFF
            label = "Switch to the customer's view" if user.role == "staff" else "Switch to the support team's view"
            if st.button(label, key="sidebar-switch"):
                switch_to(other)
                st.rerun()
            if st.button("Back to the start page"):
                sign_out()
                st.rerun()
            st.divider()
        else:
            st.write(f"Signed in as **{user.name}**")
            if st.button("Sign out"):
                sign_out()
                st.rerun()
    if user.role == "staff":
        staff_page(user)
    else:
        customer_page(user)


main()
