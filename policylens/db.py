from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from policylens.chunking import Chunk

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    doc_id TEXT NOT NULL,
    version TEXT NOT NULL,
    title TEXT NOT NULL,
    domain TEXT NOT NULL,
    doc_type TEXT NOT NULL,
    effective_date TEXT NOT NULL,
    superseded_date TEXT,
    status TEXT NOT NULL,
    access_roles TEXT NOT NULL,
    source_path TEXT NOT NULL,
    PRIMARY KEY (doc_id, version)
);

CREATE TABLE IF NOT EXISTS chunks (
    chunk_id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    version TEXT NOT NULL,
    title TEXT NOT NULL,
    domain TEXT NOT NULL,
    doc_type TEXT NOT NULL,
    effective_date TEXT NOT NULL,
    superseded_date TEXT,
    status TEXT NOT NULL,
    access_roles TEXT NOT NULL,
    heading TEXT NOT NULL,
    clause_id TEXT NOT NULL,
    text TEXT NOT NULL,
    source_path TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    roles TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS query_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    user_id TEXT NOT NULL,
    question TEXT NOT NULL,
    as_of TEXT NOT NULL,
    status TEXT NOT NULL,
    latency_ms REAL,
    retrieved_ids TEXT,
    answer_preview TEXT
);

CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id, version);
CREATE INDEX IF NOT EXISTS idx_chunks_domain ON chunks(domain);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def replace_users(conn: sqlite3.Connection, users: list[dict[str, Any]]) -> None:
    conn.execute("DELETE FROM users")
    conn.executemany(
        "INSERT INTO users (user_id, display_name, roles) VALUES (?, ?, ?)",
        [(u["id"], u["display_name"], json.dumps(u["roles"])) for u in users],
    )
    conn.commit()


def replace_corpus(conn: sqlite3.Connection, chunks: list[Chunk]) -> None:
    conn.execute("DELETE FROM chunks")
    conn.execute("DELETE FROM documents")
    seen_docs: set[tuple[str, str]] = set()
    for chunk in chunks:
        key = (chunk.doc_id, chunk.version)
        if key not in seen_docs:
            conn.execute(
                """
                INSERT INTO documents (
                    doc_id, version, title, domain, doc_type, effective_date,
                    superseded_date, status, access_roles, source_path
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chunk.doc_id,
                    chunk.version,
                    chunk.title,
                    chunk.domain,
                    chunk.doc_type,
                    chunk.effective_date,
                    chunk.superseded_date,
                    chunk.status,
                    json.dumps(chunk.access_roles),
                    chunk.source_path,
                ),
            )
            seen_docs.add(key)
        conn.execute(
            """
            INSERT INTO chunks (
                chunk_id, doc_id, version, title, domain, doc_type, effective_date,
                superseded_date, status, access_roles, heading, clause_id, text, source_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                chunk.chunk_id,
                chunk.doc_id,
                chunk.version,
                chunk.title,
                chunk.domain,
                chunk.doc_type,
                chunk.effective_date,
                chunk.superseded_date,
                chunk.status,
                json.dumps(chunk.access_roles),
                chunk.heading,
                chunk.clause_id,
                chunk.text,
                chunk.source_path,
            ),
        )
    conn.commit()


def row_to_chunk(row: sqlite3.Row) -> Chunk:
    return Chunk(
        chunk_id=row["chunk_id"],
        doc_id=row["doc_id"],
        title=row["title"],
        domain=row["domain"],
        doc_type=row["doc_type"],
        version=row["version"],
        effective_date=row["effective_date"],
        superseded_date=row["superseded_date"],
        status=row["status"],
        access_roles=json.loads(row["access_roles"]),
        heading=row["heading"],
        clause_id=row["clause_id"],
        text=row["text"],
        source_path=row["source_path"],
    )


def load_chunks(conn: sqlite3.Connection) -> list[Chunk]:
    rows = conn.execute("SELECT * FROM chunks").fetchall()
    return [row_to_chunk(row) for row in rows]


def get_user(conn: sqlite3.Connection, user_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        return None
    return {
        "id": row["user_id"],
        "display_name": row["display_name"],
        "roles": json.loads(row["roles"]),
    }


def list_users(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM users ORDER BY user_id").fetchall()
    return [
        {"id": row["user_id"], "display_name": row["display_name"], "roles": json.loads(row["roles"])}
        for row in rows
    ]


def log_query(
    conn: sqlite3.Connection,
    user_id: str,
    question: str,
    as_of: str,
    status: str,
    latency_ms: float,
    retrieved_ids: list[str],
    answer_preview: str,
) -> None:
    conn.execute(
        """
        INSERT INTO query_logs (user_id, question, as_of, status, latency_ms, retrieved_ids, answer_preview)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (user_id, question, as_of, status, latency_ms, json.dumps(retrieved_ids), answer_preview[:500]),
    )
    conn.commit()


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        "documents": conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0],
        "chunks": conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
        "users": conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "queries": conn.execute("SELECT COUNT(*) FROM query_logs").fetchone()[0],
    }
