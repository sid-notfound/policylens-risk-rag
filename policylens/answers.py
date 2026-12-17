from __future__ import annotations

import json
import re
from typing import Any

import httpx

from policylens.citations import verify_claims
from policylens.config import Settings
from policylens.retrieval import Hit

SYSTEM_PROMPT = """You answer questions about Harborline Bank risk documents.
Use only the passages provided. Do not use outside knowledge.
If the passages do not contain the answer, set refuse to true.
Every claim must cite one chunk_id from the passages and a short quote copied from that passage.
Return JSON only, with this shape:
{"refuse": false, "reason": "", "claims": [{"text": "...", "chunk_id": "...", "quote": "..."}]}
"""


def passages_block(hits: list[Hit]) -> str:
    parts = []
    for hit in hits:
        chunk = hit.chunk
        parts.append(
            f"[{chunk.chunk_id}] {chunk.title} v{chunk.version} | {chunk.heading} | "
            f"effective {chunk.effective_date}\n{chunk.text}"
        )
    return "\n\n".join(parts)


def parse_model_json(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    return json.loads(text)


def call_openrouter(settings: Settings, question: str, hits: list[Hit]) -> dict[str, Any]:
    if not settings.openrouter_api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not set")
    payload = {
        "model": settings.openrouter_model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Question: {question}\n\nPassages:\n{passages_block(hits)}",
            },
        ],
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {settings.openrouter_api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/sid-notfound/policylens-risk-rag",
        "X-Title": "PolicyLens",
    }
    with httpx.Client(timeout=60.0) as client:
        response = client.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        data = response.json()
    content = data["choices"][0]["message"]["content"]
    parsed = parse_model_json(content)
    parsed["_raw"] = content
    parsed["_model"] = data.get("model", settings.openrouter_model)
    return parsed


def answer_question(
    settings: Settings,
    question: str,
    hits: list[Hit],
    model_caller=None,
) -> dict[str, Any]:
    retrieved = [
        {
            "chunk_id": hit.chunk.chunk_id,
            "title": hit.chunk.title,
            "version": hit.chunk.version,
            "heading": hit.chunk.heading,
            "clause_id": hit.chunk.clause_id,
            "effective_date": hit.chunk.effective_date,
            "text": hit.chunk.text,
            "score": hit.score,
            "rank": hit.rank,
        }
        for hit in hits
    ]
    if not hits:
        return {
            "status": "refused",
            "reason": "No passages were available for this user and date.",
            "answer": None,
            "claims": [],
            "retrieved": retrieved,
            "citation_check": {"ok": True, "problems": [], "claims": []},
        }

    if model_caller is None and not settings.openrouter_api_key:
        return {
            "status": "refused",
            "reason": "No OpenRouter key is configured, so PolicyLens is showing retrieved passages only.",
            "answer": None,
            "claims": [],
            "retrieved": retrieved,
            "citation_check": {"ok": True, "problems": [], "claims": []},
            "flag": "llm_unavailable",
        }

    caller = model_caller or (lambda q, h: call_openrouter(settings, q, h))
    try:
        model_out = caller(question, hits)
    except Exception as exc:  # noqa: BLE001 - surface model failures as refusals
        return {
            "status": "refused",
            "reason": f"The answer model could not be called: {exc}",
            "answer": None,
            "claims": [],
            "retrieved": retrieved,
            "citation_check": {"ok": False, "problems": ["model_error"], "claims": []},
        }

    if model_out.get("refuse"):
        return {
            "status": "refused",
            "reason": model_out.get("reason") or "The documents do not contain this answer.",
            "answer": None,
            "claims": [],
            "retrieved": retrieved,
            "citation_check": {"ok": True, "problems": [], "claims": []},
            "model": model_out.get("_model"),
        }

    claims = model_out.get("claims") or []
    check = verify_claims(claims, retrieved)
    if not check["ok"]:
        return {
            "status": "refused",
            "reason": "The draft answer failed the citation check, so it was not released.",
            "answer": None,
            "claims": check["claims"],
            "retrieved": retrieved,
            "citation_check": check,
            "model": model_out.get("_model"),
            "flag": "citation_check_failed",
        }

    answer_text = " ".join(claim.get("text", "").strip() for claim in claims if claim.get("text"))
    return {
        "status": "answered",
        "reason": "",
        "answer": answer_text,
        "claims": check["claims"],
        "retrieved": retrieved,
        "citation_check": check,
        "model": model_out.get("_model"),
    }
