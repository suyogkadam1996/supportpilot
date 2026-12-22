"""Tests for RAG: chunking, storing and searching policy sections.

WHY A FAKE EMBEDDER: the real model is a 70 MB download. For testing the PLUMBING (are sections
cut correctly, stored, ranked and filtered?) a simple word-counting embedder is enough, fast and
always gives the same result. Search QUALITY with the real model is measured separately by
scripts/eval_retrieval.py.
"""

import hashlib
import math
import re
from pathlib import Path

import psycopg
import pytest

from app import rag
from app.config import get_settings
from app.tools import search_policies

POLICIES = Path(__file__).resolve().parent.parent / "data" / "policies"


class FakeEmbedder:
    """Turns text into a 384-number vector by counting words. Shared words = similar vectors."""

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * rag.EMBEDDING_DIM
        for word in re.findall(r"[a-z]+", text.lower()):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % rag.EMBEDDING_DIM] += 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]

    def embed_query(self, text):
        return self._embed(text)

    def embed_passages(self, texts):
        return [self._embed(t) for t in texts]


# ---------- chunking (no database needed) ----------
def test_chunk_markdown_splits_on_sections():
    md = "# Returns policy\n\n## Return window\nWithin 30 days.\n\n## Condition\nUnused.\n"
    chunks = rag.chunk_markdown("returns", md)
    assert [c.section for c in chunks] == ["Return window", "Condition"]
    assert chunks[0].doc_title == "Returns policy"
    assert chunks[0].content == "Within 30 days."
    assert chunks[0].source == "Returns policy > Return window"
    assert chunks[0].text_for_embedding.startswith("Returns policy > Return window")


def test_every_policy_file_produces_sections():
    chunks = rag.load_policy_chunks(POLICIES)
    assert len({c.doc_id for c in chunks}) == 8
    assert all(c.content and c.section and c.doc_title != c.doc_id for c in chunks)


# ---------- storing and searching (real database) ----------
@pytest.fixture
def conn():
    """A connection whose changes are all undone at the end, so tests never touch real data."""
    try:
        connection = psycopg.connect(get_settings().database_url, row_factory=psycopg.rows.dict_row)
    except psycopg.OperationalError:
        pytest.skip("Database not available")
    rag.ensure_schema(connection)
    connection.execute("DELETE FROM doc_chunks")  # start empty (undone by the rollback below)
    yield connection
    connection.rollback()
    connection.close()


def test_search_finds_the_right_section(conn):
    embedder = FakeEmbedder()
    rag.store_chunks(conn, rag.load_policy_chunks(POLICIES), embedder)
    results = rag.search(conn, embedder, "gift card validity years", min_score=0.0)
    assert results[0]["doc_id"] == "gift-cards"
    assert results[0]["source"] == "Gift cards > Validity"
    assert 0 < results[0]["score"] <= 1


def test_ingesting_twice_does_not_duplicate(conn):
    embedder = FakeEmbedder()
    chunks = rag.load_policy_chunks(POLICIES)
    rag.store_chunks(conn, chunks, embedder)
    rag.store_chunks(conn, chunks, embedder)
    count = conn.execute("SELECT count(*) AS n FROM doc_chunks").fetchone()["n"]
    assert count == len(chunks)


def test_min_score_filters_unrelated_results(conn):
    embedder = FakeEmbedder()
    rag.store_chunks(conn, rag.load_policy_chunks(POLICIES), embedder)
    assert rag.search(conn, embedder, "zebra quantum volcano", min_score=0.3) == []


def test_tool_tells_the_model_not_to_guess_when_nothing_matches(conn):
    embedder = FakeEmbedder()
    rag.store_chunks(conn, rag.load_policy_chunks(POLICIES), embedder)
    result = search_policies(conn, embedder, "zebra quantum volcano")
    assert result["results"] == []
    assert "Do not guess" in result["note"]
