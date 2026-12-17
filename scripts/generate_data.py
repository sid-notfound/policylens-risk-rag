#!/usr/bin/env python3
"""Turn facts.yaml and questions_seed.yaml into documents and questions.

The same seed always writes the same files. Facts come first, so every
question has a known gold answer.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def chunk_id(doc_id: str, version: str, clause_id: str) -> str:
    return f"{doc_id}::{version}::{clause_id}"


def render_document(doc: dict, version: dict) -> str:
    access = ", ".join(doc["access_roles"])
    superseded = version["superseded_date"] if version["superseded_date"] else "null"
    lines = [
        "---",
        f"doc_id: {doc['id']}",
        f"title: {doc['title']}",
        f"domain: {doc['domain']}",
        f"doc_type: {doc['doc_type']}",
        f"version: \"{version['version']}\"",
        f"effective_date: \"{version['effective_date']}\"",
        f"superseded_date: {superseded if superseded == 'null' else json.dumps(version['superseded_date'])}",
        f"status: {version['status']}",
        f"access_roles: [{access}]",
        "bank: Harborline Bank",
        "synthetic: true",
        "---",
        "",
        f"# {doc['title']}",
        "",
        f"Harborline Bank internal document. Version {version['version']}. "
        f"Effective {version['effective_date']}. Status: {version['status']}.",
        "",
        f"Access roles: {access}.",
        "",
    ]
    if version["status"] == "superseded":
        lines.append(
            f"This version was superseded on {version['superseded_date']}. "
            "Do not apply it after that date."
        )
        lines.append("")
    current_section = None
    for clause in version["clauses"]:
        section = clause["id"].split(".")[0]
        if section != current_section:
            lines.append(f"## Section {section}")
            lines.append("")
            current_section = section
        lines.append(f"### Clause {clause['id']} {clause['heading']}")
        lines.append("")
        lines.append(clause["text"])
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def filename_for(doc_id: str, version: str) -> str:
    safe_version = version.replace(".", "_")
    return f"{doc_id}_v{safe_version}.md"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_questions(questions: list[dict], docs: list[dict], users: list[dict]) -> None:
    user_ids = {user["id"] for user in users}
    known_chunks = set()
    for doc in docs:
        for version in doc["versions"]:
            for clause in version["clauses"]:
                known_chunks.add(chunk_id(doc["id"], version["version"], clause["id"]))

    if len(questions) != 100:
        raise SystemExit(f"Expected 100 questions, found {len(questions)}")

    ids = [q["id"] for q in questions]
    if len(set(ids)) != 100:
        raise SystemExit("Question ids must be unique")

    tune = [q for q in questions if q["split"] == "tune"]
    test = [q for q in questions if q["split"] == "test"]
    if len(tune) != 60 or len(test) != 40:
        raise SystemExit(f"Expected 60 tune and 40 test, found {len(tune)} and {len(test)}")

    required_types = {"exact_clause", "reworded", "version", "unanswerable", "access"}
    found_types = {q["type"] for q in questions}
    missing = required_types - found_types
    if missing:
        raise SystemExit(f"Missing question types: {sorted(missing)}")

    for question in questions:
        if question["user_id"] not in user_ids:
            raise SystemExit(f"{question['id']} uses unknown user {question['user_id']}")
        for gold in question.get("gold_chunk_ids") or []:
            if gold not in known_chunks:
                raise SystemExit(f"{question['id']} gold chunk not in facts: {gold}")
        for forbidden in question.get("forbidden_chunk_ids") or []:
            if forbidden not in known_chunks:
                raise SystemExit(f"{question['id']} forbidden chunk not in facts: {forbidden}")


def generate(out_dir: Path, seed: int) -> dict:
    facts = load_yaml(ROOT / "facts.yaml")
    seed_file = load_yaml(ROOT / "questions_seed.yaml")
    questions = list(seed_file["questions"])
    validate_questions(questions, facts["documents"], facts["users"])

    rng = random.Random(seed)
    # Shuffle only the write order of filler-free files? Documents are written
    # in a seeded order so a second run with the same seed is identical after
    # sorting by filename. Content itself does not depend on the shuffle.
    docs_dir = out_dir / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    for old in docs_dir.glob("*.md"):
        old.unlink()

    written = []
    pending = []
    for doc in facts["documents"]:
        for version in doc["versions"]:
            pending.append((doc, version))
    rng.shuffle(pending)

    for doc, version in pending:
        name = filename_for(doc["id"], version["version"])
        text = render_document(doc, version)
        path = docs_dir / name
        path.write_text(text, encoding="utf-8")
        written.append(path)

    questions_path = out_dir / "questions.jsonl"
    with questions_path.open("w", encoding="utf-8") as handle:
        for question in questions:
            handle.write(json.dumps(question, ensure_ascii=False, sort_keys=True) + "\n")

    catalog = {
        "bank": facts["meta"]["bank"],
        "seed": seed,
        "as_of": facts["meta"]["as_of"],
        "users": facts["users"],
        "roles": facts["roles"],
        "document_count": len(written),
        "question_count": len(questions),
    }
    catalog_path = out_dir / "catalog.json"
    catalog_path.write_text(json.dumps(catalog, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    manifest = {
        "seed": seed,
        "document_count": len(written),
        "question_count": len(questions),
        "files": {},
    }
    for path in sorted(written) + [questions_path, catalog_path]:
        rel = str(path.relative_to(out_dir))
        manifest["files"][rel] = sha256_bytes(path.read_bytes())

    manifest_path = out_dir / "generated_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic PolicyLens data")
    parser.add_argument("--out", default=str(ROOT / "data"))
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()
    facts = load_yaml(ROOT / "facts.yaml")
    seed = args.seed if args.seed is not None else int(facts["meta"]["seed"])
    manifest = generate(Path(args.out), seed)
    print(
        f"Wrote {manifest['document_count']} documents and "
        f"{manifest['question_count']} questions with seed {seed}"
    )


if __name__ == "__main__":
    main()
