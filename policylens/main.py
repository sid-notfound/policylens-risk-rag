from __future__ import annotations

import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from policylens.answers import answer_question
from policylens.config import active_model_name, get_settings, llm_configured
from policylens.db import connect, counts, get_user, init_db, list_users, log_query
from policylens.filters import parse_as_of
from policylens.ingest import ingest
from policylens.rate_limit import HourlyLimiter
from policylens.retrieval import SearchIndex

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("policylens")

STATIC = Path(__file__).resolve().parent / "static"


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    user_id: str
    as_of: str | None = None
    method: str = "hybrid_rerank"


class AppState:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.index = SearchIndex(self.settings)
        self.limiter = HourlyLimiter(self.settings.ask_rate_limit_per_hour)
        self.ready = False


STATE = AppState()


def ensure_index() -> None:
    settings = get_settings()
    STATE.settings = settings
    STATE.index.settings = settings
    db_path = Path(settings.database_path)
    docs_dir = Path(settings.docs_dir)
    if not docs_dir.exists() or not any(docs_dir.glob("*.md")):
        from scripts.generate_data import generate

        generate(docs_dir.parent, 42)
    conn = connect(settings.database_path)
    init_db(conn)
    stats = counts(conn)
    conn.close()
    if stats["chunks"] == 0 or not Path(settings.qdrant_path).exists():
        ingest(settings, STATE.index)
    else:
        from policylens.db import load_chunks

        STATE.index.load_models()
        conn = connect(settings.database_path)
        chunks = load_chunks(conn)
        conn.close()
        STATE.index.build(chunks)
    STATE.ready = True


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_index()
    log.info("PolicyLens ready")
    yield
    if STATE.index.client is not None:
        STATE.index.client.close()


app = FastAPI(title="PolicyLens", version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def home() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health() -> dict[str, Any]:
    conn = connect(STATE.settings.database_path)
    init_db(conn)
    stats = counts(conn)
    conn.close()
    return {
        "status": "ok" if STATE.ready else "starting",
        "documents": stats["documents"],
        "chunks": stats["chunks"],
        "rerank": STATE.settings.enable_rerank,
        "model": active_model_name(STATE.settings),
        "has_llm_key": llm_configured(STATE.settings),
    }


@app.get("/users")
def users() -> dict[str, Any]:
    conn = connect(STATE.settings.database_path)
    init_db(conn)
    payload = list_users(conn)
    conn.close()
    return {"users": payload}


@app.post("/ask")
def ask(body: AskRequest, request: Request) -> dict[str, Any]:
    client_ip = request.client.host if request.client else "unknown"
    if not STATE.limiter.allow(client_ip):
        raise HTTPException(status_code=429, detail="Question limit reached for this visitor.")

    conn = connect(STATE.settings.database_path)
    init_db(conn)
    user = get_user(conn, body.user_id)
    if not user:
        conn.close()
        raise HTTPException(status_code=400, detail="Unknown user_id")
    try:
        as_of = parse_as_of(body.as_of, STATE.settings.as_of_date)
    except ValueError as exc:
        conn.close()
        raise HTTPException(status_code=400, detail="as_of must be YYYY-MM-DD") from exc

    started = time.perf_counter()
    hits, meta = STATE.index.search(
        body.question,
        user["roles"],
        as_of,
        method=body.method,
        apply_date_filter=True,
    )
    top = hits[: STATE.settings.answer_k]
    result = answer_question(STATE.settings, body.question, top)
    latency_ms = (time.perf_counter() - started) * 1000
    log_query(
        conn,
        body.user_id,
        body.question,
        as_of,
        result["status"],
        latency_ms,
        [hit.chunk.chunk_id for hit in top],
        result.get("answer") or result.get("reason") or "",
    )
    conn.close()
    log.info(
        json.dumps(
            {
                "event": "ask",
                "user_id": body.user_id,
                "status": result["status"],
                "latency_ms": round(latency_ms, 1),
                "retrieved": [hit.chunk.chunk_id for hit in top],
            }
        )
    )
    return {
        "question": body.question,
        "user_id": body.user_id,
        "as_of": as_of,
        "search": meta,
        "latency_ms": latency_ms,
        **result,
    }


@app.post("/ingest")
def ingest_endpoint(x_admin_token: str | None = Header(default=None)) -> dict[str, Any]:
    if x_admin_token != STATE.settings.admin_token:
        raise HTTPException(status_code=403, detail="Admin token required")
    stats = ingest(STATE.settings, STATE.index)
    STATE.ready = True
    return {"status": "ingested", **stats}
