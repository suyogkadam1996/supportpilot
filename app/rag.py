"""RAG: find the right part of the shop's policy documents for a question.

WHY RAG EXISTS
An AI model doesn't know ShopEase's rules, and when it doesn't know, it may invent an answer
(it once told a customer "it should arrive in a few days" with no basis). RAG, Retrieval-Augmented
Generation, fixes this in three steps:

    1. PREPARE (once):  cut the documents into sections, turn each section into an embedding,
                        store them in Postgres.                       -> scripts/ingest_docs.py
    2. RETRIEVE (per question): turn the question into an embedding, find the closest sections.
                                                                       -> search() below
    3. GENERATE:        give those sections to the AI and tell it to answer ONLY from them,
                        and say which section it used.               -> the search_policies tool

WHAT AN EMBEDDING IS
A list of 384 numbers that captures what a text MEANS. Texts with similar meanings get similar
numbers, so "Can I send my pan back?" lands close to "Return window: you can return items within
30 days", even though they share almost no words. That is why this beats a keyword search here.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import psycopg

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"  # small (67 MB), runs on a normal CPU, good at search
EMBEDDING_DIM = 384
SCHEMA_FILE = Path(__file__).resolve().parent.parent / "db" / "002_documents.sql"


# ---------------------------------------------------------------------------
# 1. Chunking: cut each document into sections.
#    WHY by section ("## heading"): each section is about one thing (e.g. "Return window"), so a
#    search returns a complete, focused answer, and the heading makes a clear citation.
#    Cutting every 500 characters instead could split a rule in half.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Chunk:
    doc_id: str
    doc_title: str
    section: str
    content: str

    @property
    def source(self) -> str:
        """How the AI cites it, e.g. 'Returns policy > Return window'."""
        return f"{self.doc_title} > {self.section}"

    @property
    def text_for_embedding(self) -> str:
        # WHY add the title and heading: "within 30 days" alone is ambiguous; "Returns policy >
        # Return window: within 30 days" tells the embedding what the 30 days are about.
        return f"{self.source}\n{self.content}"


def chunk_markdown(doc_id: str, markdown: str) -> list[Chunk]:
    title, section, lines, chunks = doc_id, None, [], []

    def flush() -> None:
        text = "\n".join(lines).strip()
        if section and text:
            chunks.append(Chunk(doc_id, title, section, text))

    for line in markdown.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
        elif line.startswith("## "):
            flush()
            section, lines = line[3:].strip(), []
        else:
            lines.append(line)
    flush()
    return chunks


def load_policy_chunks(folder: Path) -> list[Chunk]:
    chunks = []
    for path in sorted(folder.glob("*.md")):
        chunks += chunk_markdown(path.stem, path.read_text(encoding="utf-8"))
    return chunks


# ---------------------------------------------------------------------------
# 2. Embeddings.
#    WHY an "Embedder" interface: the real model and the fake one used in tests look the same,
#    so the rest of the code doesn't care which one it gets. (Same trick as the LLM router.)
# ---------------------------------------------------------------------------
class Embedder(Protocol):
    def embed_query(self, text: str) -> list[float]: ...
    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...


class FastEmbedEmbedder:
    """Runs the embedding model locally on the CPU with fastembed.

    WHY fastembed and not sentence-transformers: it uses ONNX instead of PyTorch, so the install
    is about 10x smaller and it runs fine on a 2-core codespace. WHY local and not an API:
    free, no rate limits, and the documents never leave our machine.
    """

    def __init__(self, model_name: str = EMBEDDING_MODEL):
        self.model_name = model_name
        self._model = None  # loaded on first use, because loading takes a few seconds

    def _get_model(self):
        if self._model is None:
            from fastembed import TextEmbedding  # imported here so tests don't need the model

            cache = Path.home() / ".cache" / "fastembed"  # downloaded once (~70 MB), then reused
            self._model = TextEmbedding(self.model_name, cache_dir=str(cache))
        return self._model

    # WHY two methods: bge models are trained with a small instruction added to QUESTIONS but not
    # to documents. fastembed adds it for us in query_embed. Mixing them up lowers search quality.
    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._get_model().query_embed(text))).tolist()

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._get_model().passage_embed(texts)]


# ---------------------------------------------------------------------------
# 3. Store and search in Postgres (pgvector).
# ---------------------------------------------------------------------------
def ensure_schema(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))


def to_vector(values: list[float]) -> str:
    # pgvector accepts vectors written as text like '[0.1,0.2,...]'.
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


def store_chunks(conn: psycopg.Connection, chunks: list[Chunk], embedder: Embedder) -> int:
    vectors = embedder.embed_passages([c.text_for_embedding for c in chunks])
    # WHY delete first: running the ingest again after editing a document replaces its old
    # sections instead of keeping duplicates. Running it twice gives the same result.
    for doc_id in {c.doc_id for c in chunks}:
        conn.execute("DELETE FROM doc_chunks WHERE doc_id = %s", (doc_id,))
    for chunk, vector in zip(chunks, vectors):
        conn.execute(
            """INSERT INTO doc_chunks (doc_id, doc_title, section, content, embedding)
               VALUES (%s, %s, %s, %s, %s::vector)""",
            (chunk.doc_id, chunk.doc_title, chunk.section, chunk.content, to_vector(vector)),
        )
    return len(chunks)


def search(
    conn: psycopg.Connection,
    embedder: Embedder,
    query: str,
    k: int = 3,
    min_score: float = 0.6,
) -> list[dict[str, Any]]:
    """Return the k sections closest in meaning to the query.

    score = cosine similarity: 1.0 = same meaning, around 0 = unrelated.
    WHY 0.6: measured with scripts/eval_retrieval.py on the real model. Real questions scored 0.638
    or higher, unrelated ones (weather, pasta, a shop in Berlin) 0.538 or lower. 0.6 sits in the gap,
    so off-topic questions get no results at all and there is nothing to build a wrong answer on.
    """
    vector = to_vector(embedder.embed_query(query))
    rows = conn.execute(
        """SELECT doc_id, doc_title, section, content,
                  1 - (embedding <=> %s::vector) AS score
           FROM doc_chunks
           ORDER BY embedding <=> %s::vector
           LIMIT %s""",
        (vector, vector, k),
    ).fetchall()
    return [
        {
            "source": f"{r['doc_title']} > {r['section']}",
            "doc_id": r["doc_id"],
            "section": r["section"],
            "content": r["content"],
            "score": round(float(r["score"]), 3),
        }
        for r in rows
        if float(r["score"]) >= min_score
    ]
