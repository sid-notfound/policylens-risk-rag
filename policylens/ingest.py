from __future__ import annotations

import json
from pathlib import Path

from policylens.chunking import load_corpus
from policylens.config import Settings
from policylens.db import connect, init_db, replace_corpus, replace_users
from policylens.retrieval import SearchIndex


def ingest(settings: Settings, index: SearchIndex | None = None) -> dict:
    docs_dir = Path(settings.docs_dir)
    if not docs_dir.exists():
        raise FileNotFoundError(f"Documents not found at {docs_dir}. Run scripts/generate_data.py first.")
    chunks = load_corpus(docs_dir)
    conn = connect(settings.database_path)
    init_db(conn)
    catalog_path = Path(settings.catalog_path)
    if catalog_path.exists():
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        replace_users(conn, catalog.get("users") or [])
    replace_corpus(conn, chunks)
    conn.close()

    search_index = index or SearchIndex(settings)
    search_index.load_models()
    search_index.build(chunks)
    return {
        "documents": len({(c.doc_id, c.version) for c in chunks}),
        "chunks": len(chunks),
    }
