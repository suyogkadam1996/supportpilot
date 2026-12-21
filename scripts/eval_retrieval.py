"""Measure how well the search finds the right policy section.

WHY MEASURE: "it seems to work" is not evidence. We keep a fixed list of realistic questions and
the section that should answer each one (a "golden set"), and count how often the right section
comes back. Change the chunking, the model or the threshold, run this again, compare the numbers.

Metrics:
  hit@1  the right section is the FIRST result
  hit@3  the right section is in the top 3 (the AI sees all 3, so this matters most)

The last questions have no answer in the documents on purpose. Their top scores show how low an
unrelated match scores, which tells us where to set the minimum score.

Run:  python scripts/eval_retrieval.py      (run scripts/ingest_docs.py first)
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import rag  # noqa: E402
from app.db import get_connection  # noqa: E402


def main() -> None:
    questions = json.loads((ROOT / "data" / "eval" / "retrieval_questions.json").read_text())
    embedder = rag.FastEmbedEmbedder()
    answerable = [q for q in questions if q["expected"]]
    hit1 = hit3 = 0
    related_scores, unrelated_scores = [], []

    with get_connection() as conn:
        print(f"{'':4}{'top score':>9}  question  ->  top result")
        for q in questions:
            results = rag.search(conn, embedder, q["question"], k=3, min_score=0.0)
            found = [f"{r['doc_id']} > {r['section']}" for r in results]
            top = results[0]["score"] if results else 0.0

            if q["expected"]:
                first, in_top3 = found[:1] == [q["expected"]], q["expected"] in found
                hit1 += first
                hit3 += in_top3
                related_scores.append(top)
                mark = "OK " if first else ("~  " if in_top3 else "X  ")
            else:
                unrelated_scores.append(top)
                mark = "-- "
            print(f"{mark} {top:9.3f}  {q['question']}  ->  {found[0] if found else 'nothing'}")

    n = len(answerable)
    print("\nResults")
    print(f"  hit@1: {hit1}/{n} ({hit1 / n:.0%})")
    print(f"  hit@3: {hit3}/{n} ({hit3 / n:.0%})")
    if related_scores and unrelated_scores:
        print(f"  lowest score for a real question:      {min(related_scores):.3f}")
        print(f"  highest score for an unrelated question: {max(unrelated_scores):.3f}")
        print("  A good minimum score sits between those two numbers.")


if __name__ == "__main__":
    main()
