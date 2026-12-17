"""Reciprocal rank fusion, written here rather than imported."""

from __future__ import annotations


def reciprocal_rank_fusion(rank_lists: list[list[str]], k: int = 60) -> list[tuple[str, float]]:
    """Merge ranked id lists by rank, not by raw score.

    BM25 scores and cosine scores live on different scales, so adding them
    would let one retriever dominate. RRF uses only the rank position:

        score(d) = sum over lists of 1 / (k + rank_d)

    A document that both retrievers place near the top rises. k=60 is the
    usual default; it damps the gap between rank 1 and rank 2.
    """
    scores: dict[str, float] = {}
    for ranking in rank_lists:
        for rank, item_id in enumerate(ranking, start=1):
            scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))
