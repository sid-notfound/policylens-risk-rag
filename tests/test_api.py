from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from policylens.config import get_settings
from policylens.main import STATE, app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "policylens.db"))
    monkeypatch.setenv("QDRANT_PATH", str(tmp_path / "qdrant"))
    monkeypatch.setenv("DOCS_DIR", str(Path("data/docs").resolve()))
    monkeypatch.setenv("CATALOG_PATH", str(Path("data/catalog.json").resolve()))
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", str(Path(".fastembed_cache").resolve()))
    get_settings.cache_clear()
    STATE.settings = get_settings()
    STATE.ready = False
    with TestClient(app) as test_client:
        yield test_client
    if STATE.index.client is not None:
        STATE.index.client.close()
        STATE.index.client = None
    get_settings.cache_clear()


def test_health_and_home(client):
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["documents"] >= 55
    home = client.get("/")
    assert home.status_code == 200
    assert "PolicyLens" in home.text


def test_ingest_requires_admin_token(client):
    denied = client.post("/ingest")
    assert denied.status_code == 403
    allowed = client.post("/ingest", headers={"X-Admin-Token": "change-me"})
    assert allowed.status_code == 200
    assert allowed.json()["chunks"] > 0


def test_ask_without_key_still_returns_passages_or_refusal(client):
    response = client.post(
        "/ask",
        json={
            "question": "What is the single-borrower exposure limit today?",
            "user_id": "credit_officer",
            "as_of": "2026-12-17",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"answered", "refused"}
    assert "retrieved" in body
    assert body["retrieved"]
    assert body["retrieved"][0]["chunk_id"] == "CRD-EXP::3.0::4.1"
