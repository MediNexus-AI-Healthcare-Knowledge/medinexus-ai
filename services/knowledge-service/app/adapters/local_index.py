"""Local stand-in for Azure AI Search: SQLite full-text search plus cosine similarity."""

import json
import re
import sqlite3
import threading
from pathlib import Path

import numpy as np

from medinexus_shared.schemas import DocumentMetadata

from ..chunking import Chunk
from .index import IndexedChunk, SearchFilter

RRF_K = 60
CANDIDATES = 50
STOP_WORDS = set(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "how",
        "i",
        "in",
        "is",
        "it",
        "me",
        "must",
        "of",
        "on",
        "or",
        "our",
        "should",
        "tell",
        "that",
        "the",
        "their",
        "there",
        "this",
        "to",
        "was",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "you",
        "your",
    ]
)

SCHEMA = """
create table if not exists settings (name text primary key, value text not null);
create table if not exists chunks (
  id integer primary key, chunk_id text unique not null, version_id text not null,
  approval_status text not null, effective_date text not null, valid_until text not null,
  category text not null, department text not null, allowed_roles text not null,
  metadata text not null, section text, page_start integer not null, page_end integer not null,
  content text not null, vector blob not null
);
create index if not exists chunks_version on chunks (version_id);
create virtual table if not exists chunks_text using fts5 (title, section, content, tokenize = 'porter unicode61');
"""


class LocalSearchIndex:
    def __init__(self, path: str, embedding_name: str, dimensions: int):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._db.executescript(SCHEMA)
        self._check_embedding(f"{embedding_name}:{dimensions}")

    def _check_embedding(self, current: str) -> None:
        """Vectors from different models can't be compared, so refuse to mix them."""
        with self._lock, self._db:
            row = self._db.execute("select value from settings where name = 'embedding'").fetchone()
            if row is None:
                self._db.execute("insert into settings values ('embedding', ?)", (current,))
            elif row["value"] != current:
                raise RuntimeError(
                    f"the index was built with {row['value']}, but {current} is configured. "
                    "Delete the index file and reprocess the documents."
                )

    def ping(self) -> None:
        with self._lock:
            self._db.execute("select 1")

    def replace_version(self, chunks: list[IndexedChunk], vectors: list[list[float]]) -> None:
        version_id = chunks[0].metadata.version_id
        with self._lock, self._db:
            self._db.execute(
                "delete from chunks_text where rowid in (select id from chunks where version_id = ?)", (version_id,)
            )
            self._db.execute("delete from chunks where version_id = ?", (version_id,))
            for item, vector in zip(chunks, vectors, strict=True):
                row = {
                    **self._metadata_columns(item.metadata),
                    "chunk_id": item.chunk_id,
                    "version_id": version_id,
                    "section": item.chunk.section,
                    "page_start": item.chunk.page_start,
                    "page_end": item.chunk.page_end,
                    "content": item.chunk.text,
                    "vector": np.asarray(vector, dtype=np.float32).tobytes(),
                }
                names = ", ".join(row)
                marks = ", ".join(f":{name}" for name in row)
                rowid = self._db.execute(f"insert into chunks ({names}) values ({marks})", row).lastrowid
                self._db.execute(
                    "insert into chunks_text (rowid, title, section, content) values (?, ?, ?, ?)",
                    (rowid, item.metadata.title, item.chunk.section or "", item.chunk.text),
                )

    def update_metadata(self, metadata: DocumentMetadata) -> int:
        columns = self._metadata_columns(metadata)
        assignments = ", ".join(f"{name} = :{name}" for name in columns)
        with self._lock, self._db:
            return self._db.execute(
                f"update chunks set {assignments} where version_id = :version_id",
                {**columns, "version_id": metadata.version_id},
            ).rowcount

    @staticmethod
    def _metadata_columns(metadata: DocumentMetadata) -> dict:
        return {
            "approval_status": metadata.approval_status.value,
            "effective_date": metadata.effective_date.isoformat(),
            "valid_until": metadata.valid_until.isoformat(),
            "category": metadata.category,
            "department": metadata.department,
            "allowed_roles": json.dumps(metadata.allowed_roles),
            "metadata": metadata.model_dump_json(),
        }

    def search(self, query: str, vector: list[float], where: SearchFilter, top_k: int) -> list[IndexedChunk]:
        condition, values = self._condition(where)
        with self._lock:
            by_text = self._text_ranking(query, condition, values)
            by_vector = self._vector_ranking(vector, condition, values)
            scores: dict[int, float] = {}
            for ranking in (by_text, by_vector):
                for rank, rowid in enumerate(ranking, 1):
                    scores[rowid] = scores.get(rowid, 0.0) + 1 / (RRF_K + rank)
            best = sorted(scores, key=scores.get, reverse=True)[:top_k]
            marks = ", ".join("?" * len(best))
            rows = {r["id"]: r for r in self._db.execute(f"select * from chunks where id in ({marks})", best)}
        return [self._to_chunk(rows[rowid], scores[rowid]) for rowid in best]

    @staticmethod
    def _condition(where: SearchFilter) -> tuple[str, list]:
        def any_of(names) -> str:
            return "(" + ", ".join("?" * len(names)) + ")"

        today = where.on.isoformat()
        parts = [
            "c.approval_status = 'approved'",
            "c.effective_date <= ?",
            "c.valid_until > ?",
            f"exists (select 1 from json_each(c.allowed_roles) r where r.value in {any_of(where.roles)})",
        ]
        values = [today, today, *(role.value for role in where.roles)]
        for column, wanted in (("category", where.categories), ("department", where.departments)):
            if wanted:
                parts.append(f"c.{column} in {any_of(wanted)}")
                values += wanted
        return " and ".join(parts), values

    def _text_ranking(self, query: str, condition: str, values: list) -> list[int]:
        words = [w for w in re.findall(r"\w+", query.lower()) if w not in STOP_WORDS]
        if not words:
            return []
        match = " OR ".join(f'"{word}"' for word in dict.fromkeys(words))
        rows = self._db.execute(
            f"select c.id from chunks_text t join chunks c on c.id = t.rowid "
            f"where chunks_text match ? and {condition} order by bm25(chunks_text, 2.0, 2.0, 1.0) limit {CANDIDATES}",
            [match, *values],
        )
        return [row["id"] for row in rows]

    def _vector_ranking(self, vector: list[float], condition: str, values: list) -> list[int]:
        rows = self._db.execute(f"select c.id, c.vector from chunks c where {condition}", values).fetchall()
        if not rows:
            return []
        matrix = np.frombuffer(b"".join(row["vector"] for row in rows), dtype=np.float32).reshape(len(rows), -1)
        wanted = np.asarray(vector, dtype=np.float32)
        lengths = np.linalg.norm(matrix, axis=1) * np.linalg.norm(wanted)
        similarity = matrix @ wanted / np.where(lengths == 0, 1, lengths)
        order = np.argsort(-similarity)[:CANDIDATES]
        return [rows[i]["id"] for i in order if similarity[i] > 0]

    @staticmethod
    def _to_chunk(row: sqlite3.Row, score: float) -> IndexedChunk:
        return IndexedChunk(
            chunk_id=row["chunk_id"],
            metadata=DocumentMetadata.model_validate_json(row["metadata"]),
            chunk=Chunk(row["content"], row["section"], row["page_start"], row["page_end"]),
            score=score,
        )
