from __future__ import annotations

import re
from typing import Any

NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def extract_numbers(text: str) -> list[str]:
    found = []
    for match in NUMBER.findall(text.replace("%", "")):
        found.append(match.replace(",", ""))
    return found


def numbers_in_passage(numbers: list[str], passage: str) -> bool:
    haystack = passage.replace(",", "").lower()
    for number in numbers:
        if number not in haystack and number.rstrip("0").rstrip(".") not in haystack:
            # 7.5 should match 7.5; 7.50 should also match 7.5
            compact = number.rstrip("0").rstrip(".") if "." in number else number
            if compact not in haystack and number not in haystack:
                return False
    return True


def verify_claims(
    claims: list[dict[str, Any]],
    retrieved: list[dict[str, Any]],
    question: str = "",
) -> dict[str, Any]:
    retrieved_ids = {item["chunk_id"] for item in retrieved}
    passages = {item["chunk_id"]: item["text"] for item in retrieved}
    contexts = {}
    for item in retrieved:
        contexts[item["chunk_id"]] = " ".join(
            str(item.get(key) or "")
            for key in ("text", "title", "heading", "version", "effective_date", "chunk_id")
        )
    problems: list[str] = []
    checked = []

    if not claims:
        return {"ok": False, "problems": ["no_claims"], "claims": []}

    for claim in claims:
        chunk_id = claim.get("chunk_id") or ""
        text = claim.get("text") or ""
        quote = claim.get("quote") or ""
        item = {"chunk_id": chunk_id, "text": text, "quote": quote, "ok": True, "issues": []}
        if chunk_id not in retrieved_ids:
            item["ok"] = False
            item["issues"].append("citation_not_retrieved")
        else:
            passage = passages[chunk_id]
            if quote and normalize(quote) not in normalize(passage):
                item["ok"] = False
                item["issues"].append("quote_not_in_passage")
            question_numbers = set(extract_numbers(question))
            numbers = [n for n in extract_numbers(text) if n not in question_numbers]
            if numbers and not numbers_in_passage(numbers, contexts[chunk_id]):
                item["ok"] = False
                item["issues"].append("number_not_in_passage")
        if not item["ok"]:
            problems.extend(item["issues"])
        checked.append(item)

    return {"ok": not problems, "problems": problems, "claims": checked}
