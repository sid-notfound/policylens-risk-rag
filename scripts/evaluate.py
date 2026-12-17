#!/usr/bin/env python3
"""Measure search quality, version filtering, access leaks, latency and answers.

Search scores need no model calls. Answer scores call Gemini when
GEMINI_API_KEY is set, or OpenRouter when only OPENROUTER_API_KEY is set.
Every number written here is measured.
"""

from __future__ import annotations

import json
import os
import resource
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from policylens.answers import answer_question
from policylens.config import get_settings
from policylens.db import connect, get_user, init_db
from policylens.ingest import ingest
from policylens.retrieval import SearchIndex


def load_questions() -> list[dict]:
    path = ROOT / "data" / "questions.jsonl"
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            rows.append(json.loads(line))
    return rows


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * pct
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    weight = rank - low
    return ordered[low] * (1 - weight) + ordered[high] * weight


def first_gold_rank(hit_ids: list[str], gold: list[str]) -> int | None:
    gold_set = set(gold)
    for rank, chunk_id in enumerate(hit_ids, start=1):
        if chunk_id in gold_set:
            return rank
    return None


def rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes; Linux reports kilobytes.
    if sys.platform == "darwin":
        return usage / (1024 * 1024)
    return usage / 1024


def evaluate_search(index: SearchIndex, questions: list[dict], users: dict) -> dict:
    methods = ["bm25", "vector", "hybrid", "hybrid_rerank"]
    answerable = [q for q in questions if q["expect"] == "answer" and q.get("gold_chunk_ids")]
    version_qs = [q for q in questions if q["type"] == "version"]
    access_qs = [q for q in questions if q["type"] == "access" and q.get("restricted")]

    method_scores = {}
    for method in methods:
        hits_at_5 = 0
        rr_sum = 0.0
        latencies = []
        for question in answerable:
            user = users[question["user_id"]]
            hits, meta = index.search(
                question["question"],
                user["roles"],
                question["as_of"],
                method=method,
                apply_date_filter=True,
            )
            ids = [hit.chunk.chunk_id for hit in hits[:5]]
            rank = first_gold_rank(ids, question["gold_chunk_ids"])
            if rank is not None:
                hits_at_5 += 1
                rr_sum += 1.0 / rank
            latencies.append(meta["latency_ms"])
        n = len(answerable) or 1
        method_scores[method] = {
            "n_answerable": len(answerable),
            "recall_at_5": hits_at_5 / n,
            "mrr": rr_sum / n,
            "latency_ms_p50": percentile(latencies, 0.50),
            "latency_ms_p95": percentile(latencies, 0.95),
        }

    def superseded_count(apply_date_filter: bool) -> dict:
        retrieved = 0
        questions_with_superseded = 0
        for question in version_qs:
            user = users[question["user_id"]]
            hits, _ = index.search(
                question["question"],
                user["roles"],
                question["as_of"],
                method="hybrid_rerank",
                apply_date_filter=apply_date_filter,
            )
            bad = 0
            for hit in hits[:5]:
                superseded = hit.chunk.superseded_date
                if superseded and superseded < question["as_of"]:
                    bad += 1
                if hit.chunk.effective_date > question["as_of"]:
                    bad += 1
            retrieved += bad
            if bad:
                questions_with_superseded += 1
        return {
            "version_questions": len(version_qs),
            "superseded_or_not_yet_effective_passages_in_top5": retrieved,
            "questions_with_any_such_passage": questions_with_superseded,
        }

    leaks = []
    for question in access_qs:
        user = users[question["user_id"]]
        hits, _ = index.search(
            question["question"],
            user["roles"],
            question["as_of"],
            method="hybrid_rerank",
            apply_date_filter=True,
        )
        for hit in hits:
            if not set(user["roles"]).intersection(hit.chunk.access_roles):
                leaks.append({"question_id": question["id"], "chunk_id": hit.chunk.chunk_id})

    return {
        "methods": method_scores,
        "date_filter": {
            "with_date_filter": superseded_count(True),
            "without_date_filter": superseded_count(False),
        },
        "restricted_leaks": len(leaks),
        "restricted_leak_examples": leaks[:10],
        "memory_mb_max_rss": rss_mb(),
        "rerank_enabled": index.settings.enable_rerank,
    }


def evaluate_answers(index: SearchIndex, questions: list[dict], users: dict, settings) -> dict:
    test_qs = [q for q in questions if q["split"] == "test"]
    if not (settings.gemini_api_key or settings.openrouter_api_key):
        return {
            "status": "skipped",
            "reason": "No Gemini or OpenRouter key is set, so answer metrics were not measured.",
            "n_test": len(test_qs),
        }

    citation_ok = 0
    citation_total = 0
    refusal_ok = 0
    refusal_total = 0
    rows = []
    for question in test_qs:
        user = users[question["user_id"]]
        hits, _ = index.search(
            question["question"],
            user["roles"],
            question["as_of"],
            method="hybrid_rerank",
            apply_date_filter=True,
        )
        result = answer_question(settings, question["question"], hits[:5])
        row = {
            "id": question["id"],
            "expect": question["expect"],
            "status": result["status"],
            "answer": result.get("answer"),
            "reason": result.get("reason"),
        }
        if question["expect"] == "answer":
            citation_total += 1
            cited = {claim.get("chunk_id") for claim in result.get("claims") or []}
            gold = set(question.get("gold_chunk_ids") or [])
            contains_ok = all(
                needle.lower() in (result.get("answer") or "").lower()
                for needle in question.get("gold_contains") or []
            )
            good = result["status"] == "answered" and bool(cited & gold) and contains_ok
            row["correct_citation"] = good
            if good:
                citation_ok += 1
        else:
            refusal_total += 1
            good = result["status"] == "refused"
            row["correct_refusal"] = good
            if good:
                refusal_ok += 1
        rows.append(row)
        time.sleep(1.2)

    return {
        "status": "measured",
        "n_test": len(test_qs),
        "correct_citations": citation_ok,
        "citation_questions": citation_total,
        "correct_citation_rate": citation_ok / citation_total if citation_total else None,
        "correct_refusals": refusal_ok,
        "refusal_questions": refusal_total,
        "correct_refusal_rate": refusal_ok / refusal_total if refusal_total else None,
        "model": settings.gemini_model if settings.gemini_api_key else settings.openrouter_model,
        "provider": "gemini" if settings.gemini_api_key else "openrouter",
        "rows": rows,
    }


def write_markdown(search: dict, answers: dict, path: Path) -> None:
    lines = [
        "# PolicyLens evaluation results",
        "",
        "All scores come from synthetic Harborline Bank documents.",
        "",
        "## Search",
        "",
        "| Method | Recall@5 | MRR | p50 ms | p95 ms |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for method, row in search["methods"].items():
        lines.append(
            f"| {method} | {row['recall_at_5']:.3f} | {row['mrr']:.3f} | "
            f"{row['latency_ms_p50']:.1f} | {row['latency_ms_p95']:.1f} |"
        )
    with_f = search["date_filter"]["with_date_filter"]
    without_f = search["date_filter"]["without_date_filter"]
    lines += [
        "",
        "## Version filter",
        "",
        f"- With date filter: {with_f['superseded_or_not_yet_effective_passages_in_top5']} stale or future passages in top 5 across {with_f['version_questions']} version questions.",
        f"- Without date filter: {without_f['superseded_or_not_yet_effective_passages_in_top5']} stale or future passages in top 5 across {without_f['version_questions']} version questions.",
        "",
        "## Access",
        "",
        f"- Restricted passages leaked: {search['restricted_leaks']}",
        "",
        "## Memory",
        "",
        f"- Max RSS: {search['memory_mb_max_rss']:.1f} MB",
        f"- Rerank enabled: {search['rerank_enabled']}",
        "",
        "## Answers on the 40-question test set",
        "",
    ]
    if answers.get("status") != "measured":
        lines.append(f"- Status: {answers.get('status')}. {answers.get('reason')}")
    else:
        lines.append(
            f"- Correct citations: {answers['correct_citations']} / {answers['citation_questions']}"
        )
        lines.append(
            f"- Correct refusals: {answers['correct_refusals']} / {answers['refusal_questions']}"
        )
        lines.append(f"- Model: {answers['model']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    answers_only = "--answers-only" in sys.argv
    settings = get_settings()
    questions = load_questions()
    catalog = json.loads((ROOT / "data" / "catalog.json").read_text(encoding="utf-8"))
    users = {user["id"]: user for user in catalog["users"]}

    index = SearchIndex(settings)
    ingest(settings, index)

    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    if answers_only:
        search = json.loads((out / "search_eval.json").read_text(encoding="utf-8"))
    else:
        search = evaluate_search(index, questions, users)
        (out / "search_eval.json").write_text(json.dumps(search, indent=2) + "\n", encoding="utf-8")
    answers = evaluate_answers(index, questions, users, settings)
    (out / "answer_eval.json").write_text(json.dumps(answers, indent=2) + "\n", encoding="utf-8")
    write_markdown(search, answers, out / "summary.md")
    print(json.dumps({"search": search["methods"], "leaks": search["restricted_leaks"], "answers": answers}, indent=2)[:4000])


if __name__ == "__main__":
    main()
