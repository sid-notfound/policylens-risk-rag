from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from qdrant_client import QdrantClient, models
from rank_bm25 import BM25Okapi

from policylens.chunking import Chunk
from policylens.config import Settings
from policylens.filters import filter_chunks
from policylens.fusion import reciprocal_rank_fusion
from policylens.tokenize import tokenize


@dataclass
class Hit:
    chunk: Chunk
    score: float
    rank: int
    source: str


class SearchIndex:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.chunks: list[Chunk] = []
        self.by_id: dict[str, Chunk] = {}
        self.bm25: BM25Okapi | None = None
        self.bm25_ids: list[str] = []
        self.client: QdrantClient | None = None
        self.embedder = None
        self.reranker = None

    def load_models(self) -> None:
        from fastembed import TextEmbedding
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        cache = self.settings.fastembed_cache_path
        Path(cache).mkdir(parents=True, exist_ok=True)
        self.embedder = TextEmbedding(model_name=self.settings.embedding_model, cache_dir=cache)
        if self.settings.enable_rerank:
            self.reranker = TextCrossEncoder(model_name=self.settings.rerank_model, cache_dir=cache)

    def build(self, chunks: list[Chunk]) -> None:
        self.chunks = chunks
        self.by_id = {chunk.chunk_id: chunk for chunk in chunks}
        self._rebuild_bm25(chunks)
        self._rebuild_vectors(chunks)

    def _rebuild_bm25(self, chunks: list[Chunk]) -> None:
        self.bm25_ids = [chunk.chunk_id for chunk in chunks]
        corpus = [tokenize(f"{chunk.title} {chunk.heading} {chunk.text}") for chunk in chunks]
        self.bm25 = BM25Okapi(corpus) if corpus else None

    def _rebuild_vectors(self, chunks: list[Chunk]) -> None:
        if self.embedder is None:
            self.load_models()
        Path(self.settings.qdrant_path).mkdir(parents=True, exist_ok=True)
        if self.client is not None:
            self.client.close()
        self.client = QdrantClient(path=self.settings.qdrant_path)
        name = self.settings.collection_name
        if self.client.collection_exists(name):
            self.client.delete_collection(name)
        self.client.create_collection(
            collection_name=name,
            vectors_config=models.VectorParams(
                size=self.settings.embedding_dim,
                distance=models.Distance.COSINE,
            ),
        )
        texts = [f"{chunk.title}. {chunk.heading}. {chunk.text}" for chunk in chunks]
        vectors = list(self.embedder.embed(texts))
        points = []
        for idx, (chunk, vector) in enumerate(zip(chunks, vectors)):
            points.append(
                models.PointStruct(
                    id=idx,
                    vector=vector.tolist(),
                    payload=chunk.payload(),
                )
            )
        if points:
            self.client.upsert(collection_name=name, points=points)

    def allowed_chunks(
        self,
        user_roles: list[str],
        as_of: str,
        apply_date_filter: bool = True,
    ) -> list[Chunk]:
        return filter_chunks(self.chunks, user_roles, as_of, apply_date_filter)

    def search_bm25(self, query: str, allowed: list[Chunk], k: int) -> list[Hit]:
        if not allowed or self.bm25 is None:
            return []
        allowed_ids = {chunk.chunk_id for chunk in allowed}
        scores = self.bm25.get_scores(tokenize(query))
        ranked = []
        for chunk_id, score in zip(self.bm25_ids, scores):
            if chunk_id in allowed_ids:
                ranked.append((chunk_id, float(score)))
        ranked.sort(key=lambda pair: (-pair[1], pair[0]))
        hits = []
        for rank, (chunk_id, score) in enumerate(ranked[:k], start=1):
            hits.append(Hit(chunk=self.by_id[chunk_id], score=score, rank=rank, source="bm25"))
        return hits

    def search_vectors(self, query: str, allowed: list[Chunk], k: int) -> list[Hit]:
        if not allowed or self.client is None or self.embedder is None:
            return []
        allowed_ids = [chunk.chunk_id for chunk in allowed]
        query_vec = list(self.embedder.query_embed(query))[0]
        result = self.client.query_points(
            collection_name=self.settings.collection_name,
            query=query_vec.tolist(),
            query_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="chunk_id",
                        match=models.MatchAny(any=allowed_ids),
                    )
                ]
            ),
            limit=k,
            with_payload=True,
        )
        hits = []
        for rank, point in enumerate(result.points, start=1):
            chunk_id = point.payload["chunk_id"]
            hits.append(
                Hit(chunk=self.by_id[chunk_id], score=float(point.score), rank=rank, source="vector")
            )
        return hits

    def rerank(self, query: str, hits: list[Hit]) -> list[Hit]:
        if not hits or self.reranker is None:
            return hits
        docs = [f"{hit.chunk.title}. {hit.chunk.heading}. {hit.chunk.text}" for hit in hits]
        scores = list(self.reranker.rerank(query, docs))
        order = sorted(range(len(hits)), key=lambda i: (-float(scores[i]), hits[i].chunk.chunk_id))
        reranked = []
        for rank, idx in enumerate(order, start=1):
            hit = hits[idx]
            reranked.append(Hit(chunk=hit.chunk, score=float(scores[idx]), rank=rank, source="rerank"))
        return reranked

    def search(
        self,
        query: str,
        user_roles: list[str],
        as_of: str,
        method: str = "hybrid_rerank",
        apply_date_filter: bool = True,
        k: int | None = None,
    ) -> tuple[list[Hit], dict[str, Any]]:
        started = time.perf_counter()
        retrieve_k = k or self.settings.retrieve_k
        allowed = self.allowed_chunks(user_roles, as_of, apply_date_filter)
        bm25_hits = self.search_bm25(query, allowed, retrieve_k)
        vector_hits = self.search_vectors(query, allowed, retrieve_k)

        if method == "bm25":
            fused_hits = bm25_hits
        elif method == "vector":
            fused_hits = vector_hits
        else:
            fused = reciprocal_rank_fusion(
                [[hit.chunk.chunk_id for hit in bm25_hits], [hit.chunk.chunk_id for hit in vector_hits]],
                k=self.settings.rrf_k,
            )
            fused_hits = []
            for rank, (chunk_id, score) in enumerate(fused[:retrieve_k], start=1):
                fused_hits.append(Hit(chunk=self.by_id[chunk_id], score=score, rank=rank, source="hybrid"))
            if method == "hybrid_rerank" and self.settings.enable_rerank:
                fused_hits = self.rerank(query, fused_hits)

        elapsed_ms = (time.perf_counter() - started) * 1000
        meta = {
            "allowed_chunks": len(allowed),
            "latency_ms": elapsed_ms,
            "method": method,
            "date_filter": apply_date_filter,
        }
        return fused_hits, meta
