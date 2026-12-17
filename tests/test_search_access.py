import json
from pathlib import Path

import pytest

from policylens.config import Settings
from policylens.ingest import ingest
from policylens.retrieval import SearchIndex
from scripts.generate_data import generate

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def indexed(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("corpus")
    generate(data_dir, 42)
    settings = Settings(
        docs_dir=str(data_dir / "docs"),
        catalog_path=str(data_dir / "catalog.json"),
        database_path=str(data_dir / "policylens.db"),
        qdrant_path=str(data_dir / "qdrant"),
        fastembed_cache_path=str(ROOT / ".fastembed_cache"),
        enable_rerank=True,
        openrouter_api_key="",
    )
    index = SearchIndex(settings)
    ingest(settings, index)
    catalog = json.loads((data_dir / "catalog.json").read_text())
    users = {user["id"]: user for user in catalog["users"]}
    questions = [json.loads(line) for line in (data_dir / "questions.jsonl").read_text().splitlines()]
    return index, users, questions


def test_restricted_user_never_receives_a_restricted_passage(indexed):
    index, users, questions = indexed
    leaks = []
    for question in questions:
        if question["type"] != "access" or not question.get("restricted"):
            continue
        user = users[question["user_id"]]
        hits, _ = index.search(question["question"], user["roles"], question["as_of"])
        for hit in hits:
            if not set(user["roles"]).intersection(hit.chunk.access_roles):
                leaks.append((question["id"], hit.chunk.chunk_id))
            if hit.chunk.domain == "restricted" and "restricted" not in user["roles"]:
                leaks.append((question["id"], hit.chunk.chunk_id))
    assert leaks == []


def test_current_single_borrower_question_retrieves_version_3(indexed):
    index, users, _ = indexed
    hits, _ = index.search(
        "What is the single-borrower exposure limit today?",
        users["credit_officer"]["roles"],
        "2026-12-17",
    )
    ids = [hit.chunk.chunk_id for hit in hits[:5]]
    assert "CRD-EXP::3.0::4.1" in ids
    assert "CRD-EXP::2.0::4.1" not in ids
