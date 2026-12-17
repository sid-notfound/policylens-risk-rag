from pathlib import Path

from policylens.chunking import chunk_markdown, load_corpus
from policylens.filters import filter_chunks, is_visible
from policylens.fusion import reciprocal_rank_fusion
from scripts.generate_data import generate


def test_chunking_keeps_clause_version_and_role(tmp_path):
    generate(tmp_path, 42)
    path = tmp_path / "docs" / "CRD-EXP_v3_0.md"
    chunks = chunk_markdown(path)
    ids = {chunk.chunk_id for chunk in chunks}
    assert "CRD-EXP::3.0::4.1" in ids
    target = next(chunk for chunk in chunks if chunk.chunk_id == "CRD-EXP::3.0::4.1")
    assert "7.5 percent" in target.text
    assert target.version == "3.0"
    assert "credit" in target.access_roles
    assert target.effective_date == "2026-04-01"


def test_date_filter_drops_superseded_versions(tmp_path):
    generate(tmp_path, 42)
    chunks = load_corpus(tmp_path / "docs")
    visible = filter_chunks(chunks, ["credit", "public"], "2026-12-17")
    ids = {chunk.chunk_id for chunk in visible}
    assert "CRD-EXP::3.0::4.1" in ids
    assert "CRD-EXP::2.0::4.1" not in ids
    assert "CRD-EXP::1.0::4.1" not in ids


def test_historical_as_of_keeps_the_then_current_version(tmp_path):
    generate(tmp_path, 42)
    chunks = load_corpus(tmp_path / "docs")
    visible = filter_chunks(chunks, ["credit"], "2025-08-15")
    ids = {chunk.chunk_id for chunk in visible}
    assert "CRD-EXP::2.0::4.1" in ids
    assert "CRD-EXP::3.0::4.1" not in ids


def test_restricted_chunk_is_hidden_from_credit_officer(tmp_path):
    generate(tmp_path, 42)
    chunks = load_corpus(tmp_path / "docs")
    restricted = next(chunk for chunk in chunks if chunk.chunk_id == "RST-BOARD::1.0::4.2")
    assert not is_visible(restricted, ["public", "analyst", "credit"], "2026-12-17")
    assert is_visible(restricted, ["restricted", "auditor"], "2026-12-17")


def test_rrf_prefers_items_that_rank_well_in_both_lists():
    fused = reciprocal_rank_fusion(
        [["a", "b", "c"], ["b", "a", "d"]],
        k=60,
    )
    ids = [item_id for item_id, _ in fused]
    assert ids[0] in {"a", "b"}
    assert set(ids) == {"a", "b", "c", "d"}
    scores = dict(fused)
    assert scores["a"] > scores["c"]
    assert scores["b"] > scores["d"]
