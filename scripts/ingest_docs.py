"""Load the policy documents into the database (step 1 of RAG: PREPARE).

WHY A SEPARATE SCRIPT: preparing documents is slow and happens rarely (when a policy changes).
Answering questions is fast and happens all the time. Real systems split them the same way:
an "ingestion pipeline" runs in the background, and the chatbot only searches.

Run:  python scripts/ingest_docs.py
Run it again whenever you edit a file in data/policies. It replaces the old sections.
"""

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # so "import app" works

from app import rag  # noqa: E402
from app.db import get_connection  # noqa: E402

POLICY_FOLDER = ROOT / "data" / "policies"


def main() -> None:
    chunks = rag.load_policy_chunks(POLICY_FOLDER)
    docs = sorted({c.doc_id for c in chunks})
    print(f"Found {len(docs)} documents, {len(chunks)} sections: {', '.join(docs)}")

    print("Loading the embedding model (the first time, this downloads about 70 MB)...")
    start = time.time()
    embedder = rag.FastEmbedEmbedder()
    embedder.embed_query("warm up")
    print(f"   model ready in {time.time() - start:.1f}s")

    with get_connection() as conn:
        rag.ensure_schema(conn)
        stored = rag.store_chunks(conn, chunks, embedder)
        total = conn.execute("SELECT count(*) AS n FROM doc_chunks").fetchone()["n"]

    print(f"Stored {stored} sections. The database now holds {total} sections.")


if __name__ == "__main__":
    main()
