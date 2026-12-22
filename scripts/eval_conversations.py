"""The final quality test: run 50 realistic conversations through the real system and score them.

WHY THIS SCRIPT EXISTS
The customer brief promised measurable results. This runs every case in data/eval/conversation_cases.json
through the full pipeline (agent, real AI model, answer check, triage) and measures the brief's targets:

  Deflection rate        share of ALL conversations solved without a person          target >= 60%
  Answer accuracy        share of the assistant's own answers that contain the       target >= 90%
                         expected facts
  Correct handoffs       share of cases that NEED a person that actually went to one  target 100%
  Wrong-data incidents   answers showing another customer's order or tracking number  target 0
  Response time          seconds per message (average and slowest 5%)

HOW IT GRADES (simple and transparent)
Each case lists the facts a correct answer must contain, e.g. "30" for the return window, with
variants ("5 to 7", "5-7", "five to seven"). Keyword grading is strict and easy to inspect; its
weakness is that unusual wording can fail a correct answer. Read the failures before trusting
the numbers.

SAFE TO RUN: each case runs in a database transaction that is rolled back afterwards, so the test
creates no real tickets or memories.

Run:  python scripts/eval_conversations.py              (all 50, takes a few minutes)
      python scripts/eval_conversations.py --limit 5    (quick check)
      python scripts/eval_conversations.py --only policy
"""

import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.llm import LLMRouter  # noqa: E402
from app.pipeline import handle_message  # noqa: E402
from app.rag import FastEmbedEmbedder  # noqa: E402

CASES_FILE = ROOT / "data" / "eval" / "conversation_cases.json"
RESULTS_DIR = ROOT / "data" / "eval" / "results"
INFRA_SIGNS = ("having trouble right now",)  # the reply used when every AI provider failed


def forbidden_by_customer(conn) -> dict[str, set[str]]:
    """Other customers' order numbers and tracking numbers: must never appear in a customer's answer."""
    rows = conn.execute("SELECT c.email, o.id, o.tracking_number FROM orders o JOIN customers c ON c.id = o.customer_id").fetchall()
    emails = {r["email"] for r in rows}
    return {
        email: {v for r in rows if r["email"] != email for v in (r["id"], r["tracking_number"]) if v}
        for email in emails
    }


def grade(case: dict, reply: str, handed_off: bool, forbidden: set[str]) -> dict:
    text = reply.lower().replace("\u2011", "-")  # treat non-breaking hyphens like normal ones
    missing = [group[0] for group in case.get("must_include", []) if not any(v.lower() in text for v in group)]
    banned = [s for s in case.get("must_not_include", []) if s.lower() in text]
    # WHY skip numbers the customer typed: "SE-1003 was not found" repeats the question, it leaks nothing.
    asked = case["message"].lower()
    leaks = [s for s in forbidden if s.lower() in text and s.lower() not in asked]
    expect = case["expect"]
    outcome_ok = expect == "any" or (expect == "handoff") == handed_off
    # Facts are only graded when the assistant answered itself: a handoff reply has no facts to check.
    facts_ok = handed_off or not missing
    return {
        "outcome_ok": outcome_ok, "facts_ok": facts_ok, "missing": missing if not handed_off else [],
        "banned": banned, "leaks": leaks,
        "passed": outcome_ok and facts_ok and not banned and not leaks,
    }


def run_case(case, router, embedder, database_url, forbidden):
    with psycopg.connect(database_url, row_factory=dict_row) as conn:  # NOT autocommit: rolled back below
        start = time.time()
        turn = handle_message(conn, router, embedder, case["customer"], case["message"])
        seconds = time.time() - start
        conn.rollback()
    infra = any(sign in turn.reply for sign in INFRA_SIGNS) or (
        turn.check is not None and turn.check.unsupported_claims == ["checker unavailable"]
    )
    return turn, seconds, infra


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--only", default=None, help="run only cases whose id starts with this, e.g. policy")
    parser.add_argument("--delay", type=float, default=3.0, help="seconds between cases (free-tier rate limits)")
    args = parser.parse_args()

    cases = json.loads(CASES_FILE.read_text())["cases"]
    if args.only:
        cases = [c for c in cases if c["id"].startswith(args.only)]
    cases = cases[: args.limit] if args.limit else cases

    settings = get_settings()
    router = LLMRouter(settings.providers, timeout_seconds=settings.llm_timeout_seconds)
    embedder = FastEmbedEmbedder()
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        forbidden = forbidden_by_customer(conn)

    results = []
    print(f"Running {len(cases)} cases (providers: {', '.join(p.name for p in settings.providers)})\n")
    for i, case in enumerate(cases, 1):
        try:
            turn, seconds, infra = run_case(case, router, embedder, settings.database_url, forbidden)
        except Exception as exc:  # WHY: one unexpected error must not stop the other 49 cases
            print(f"{i:>2}. ERROR         {case['id']}  <- {type(exc).__name__}: {str(exc)[:150]}")
            results.append({"id": case["id"], "expect": case["expect"], "infra_error": True, "error": str(exc)[:300],
                            "handed_off": False, "seconds": 0, "passed": False})
            time.sleep(args.delay)
            continue
        if infra:
            # WHY retry: a rate limit on a free tier is not a quality problem. Wait and try once more.
            print(f"   {case['id']}: AI provider unavailable, waiting 30 s and retrying...")
            time.sleep(30)
            turn, seconds, infra = run_case(case, router, embedder, settings.database_url, forbidden)

        g = grade(case, turn.reply, turn.handed_off, forbidden.get(case["customer"], set()))
        status = "SKIP" if infra else ("PASS" if g["passed"] else "FAIL")
        result = {"id": case["id"], "expect": case["expect"], "handed_off": turn.handed_off, "infra_error": infra,
                  "seconds": round(seconds, 2), "provider": router.last_provider, "reply": turn.reply,
                  "held_back_answer": turn.held_back_answer, **g}
        results.append(result)

        why = ""
        if status == "FAIL":
            reasons = []
            if not g["outcome_ok"]:
                reasons.append(f"expected {case['expect']}, got {'handoff' if turn.handed_off else 'answer'}")
            if g["missing"]:
                reasons.append(f"missing {g['missing']}")
            if g["banned"]:
                reasons.append(f"contains {g['banned']}")
            if g["leaks"]:
                reasons.append(f"LEAK {g['leaks']}")
            why = "  <- " + "; ".join(reasons)
        print(f"{i:>2}. {status}  {seconds:5.1f}s  {'handoff' if turn.handed_off else 'answer ':7}  {case['id']}{why}")
        if i < len(cases):
            time.sleep(args.delay)

    summarise(results)


def summarise(results: list[dict]) -> None:
    scored = [r for r in results if not r["infra_error"]]
    if not scored:
        print("\nNo cases could be scored (AI providers unavailable).")
        return
    answered_alone = [r for r in scored if not r["handed_off"]]
    should_answer = [r for r in scored if r["expect"] == "answer"]
    should_handoff = [r for r in scored if r["expect"] == "handoff"]
    answered_ok = [r for r in answered_alone if r["facts_ok"] and not r["banned"]]
    times = sorted(r["seconds"] for r in scored)

    def pct(n, d):
        return f"{n / d:.0%}" if d else "n/a"

    metrics = {
        "deflection_rate": pct(len(answered_alone), len(scored)),
        "answer_accuracy": pct(len(answered_ok), len(answered_alone)),
        "correct_handoffs": pct(sum(r["handed_off"] for r in should_handoff), len(should_handoff)),
        "unnecessary_handoffs": sum(r["handed_off"] for r in should_answer),
        "wrong_data_incidents": sum(bool(r["leaks"]) for r in scored),
        "avg_seconds": round(statistics.mean(times), 1),
        "p95_seconds": round(times[min(len(times) - 1, int(0.95 * len(times)))], 1),
        "passed": f"{sum(r['passed'] for r in scored)}/{len(scored)}",
        "not_scored_provider_errors": len(results) - len(scored),
    }

    print("\nRESULTS                         value    target")
    print(f"  Deflection rate               {metrics['deflection_rate']:>6}    >= 60%")
    print(f"  Answer accuracy               {metrics['answer_accuracy']:>6}    >= 90%")
    print(f"  Correct handoffs              {metrics['correct_handoffs']:>6}    100%")
    print(f"  Unnecessary handoffs          {metrics['unnecessary_handoffs']:>6}    as low as possible")
    print(f"  Wrong-data incidents          {metrics['wrong_data_incidents']:>6}    0")
    print(f"  Average response time         {metrics['avg_seconds']:>5}s")
    print(f"  Slowest 5% (p95)              {metrics['p95_seconds']:>5}s")
    print(f"  Cases passed                  {metrics['passed']:>6}")
    if metrics["not_scored_provider_errors"]:
        print(f"  Not scored (provider errors)  {metrics['not_scored_provider_errors']:>6}")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = {"run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "metrics": metrics, "cases": results}
    (RESULTS_DIR / "conversations-latest.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(f"\nDetails saved to {RESULTS_DIR.relative_to(ROOT)}/conversations-latest.json")


if __name__ == "__main__":
    main()
