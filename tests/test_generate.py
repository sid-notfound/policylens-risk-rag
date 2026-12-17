import hashlib
import json
from pathlib import Path

from scripts.generate_data import generate

ROOT = Path(__file__).resolve().parents[1]


def _hash_tree(folder: Path) -> dict[str, str]:
    hashes = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file() and path.name != "generated_manifest.json":
            hashes[str(path.relative_to(folder))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def test_same_seed_writes_the_same_files(tmp_path):
    first = tmp_path / "a"
    second = tmp_path / "b"
    generate(first, 42)
    generate(second, 42)
    assert _hash_tree(first) == _hash_tree(second)


def test_generated_corpus_size_and_questions(tmp_path):
    out = tmp_path / "data"
    manifest = generate(out, 42)
    docs = list((out / "docs").glob("*.md"))
    assert 55 <= len(docs) <= 70
    assert manifest["document_count"] == len(docs)
    questions = [json.loads(line) for line in (out / "questions.jsonl").read_text().splitlines()]
    assert len(questions) == 100
    assert sum(1 for q in questions if q["split"] == "tune") == 60
    assert sum(1 for q in questions if q["split"] == "test") == 40
    types = {q["type"] for q in questions}
    assert {"exact_clause", "reworded", "version", "unanswerable", "access"} <= types


def test_committed_data_matches_generator(tmp_path):
    generate(tmp_path / "fresh", 42)
    committed = ROOT / "data"
    if not (committed / "generated_manifest.json").exists():
        return
    fresh_docs = {p.name: p.read_text() for p in (tmp_path / "fresh" / "docs").glob("*.md")}
    committed_docs = {p.name: p.read_text() for p in (committed / "docs").glob("*.md")}
    assert fresh_docs == committed_docs
    assert (tmp_path / "fresh" / "questions.jsonl").read_text() == (committed / "questions.jsonl").read_text()
