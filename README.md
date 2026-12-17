# PolicyLens

PolicyLens answers questions about a bank’s risk policies and shows the exact passage behind each answer.

**Synthetic-data notice:** Harborline Bank, every policy, limit, minute and incident in this repository is invented. Scores below come from that synthetic corpus and may be higher than on real documents.

## Results

Search metrics were measured on 74 answerable questions. They need no model calls. Full files: [`results/search_eval.json`](results/search_eval.json), [`results/search_eval_no_rerank.json`](results/search_eval_no_rerank.json), [`results/summary.md`](results/summary.md), [`results/corpus_stats.json`](results/corpus_stats.json).

| Method | Recall@5 | MRR | p50 search ms | p95 search ms |
| --- | ---: | ---: | ---: | ---: |
| BM25 | 0.986 | 0.930 | 15.9 | 19.6 |
| Vectors | 0.973 | 0.885 | 15.6 | 19.1 |
| Hybrid (RRF) | 0.986 | 0.952 | 15.4 | 19.5 |
| Hybrid + rerank | 1.000 | 0.934 | 81.4 | 96.2 |

Hybrid search did **not** beat BM25 on recall@5 (both 0.986). Hybrid did beat vector search on recall@5 (0.986 vs 0.973) and had the highest MRR among the first-stage methods (0.952). Reranking lifted recall@5 to 1.000 and lowered MRR to 0.934, so the gold clause stayed in the top 5 but was not always first.

| Check | Result |
| --- | --- |
| Stale or future passages in top 5, date filter on | 0 across 18 version questions |
| Stale or future passages in top 5, date filter off | 45 across 18 version questions |
| Restricted passages leaked | 0 |
| Max RSS with rerank | 433.5 MB |
| Max RSS without rerank | 346.5 MB |
| Search p50 / p95 without rerank | 16.0 ms / 20.5 ms (`hybrid_rerank` method name, reranker disabled) |

Answer quality on the 40-question test set was **not measured**. [`results/answer_eval.json`](results/answer_eval.json) records that `OPENROUTER_API_KEY` was not set. Free OpenRouter models allow 50 requests a day without purchased credits.

Corpus size, from [`results/corpus_stats.json`](results/corpus_stats.json): 63 Markdown documents, 399 chunks, 100 questions (60 tune, 40 test), seed 42.

## Demo

Local demo: `docker compose up`, then open [http://localhost:8000](http://localhost:8000).

A public host is not attached yet. [`render.yaml`](render.yaml) is ready for Render’s free web service, with reranking turned off because this process used 433.5 MB with the reranker loaded. Put `OPENROUTER_API_KEY` in the host settings. Questions are limited per visitor.

Without a key, `/ask` still retrieves passages and refuses to invent a generated answer.

## Example

Question, as a credit officer on 2026-12-17:

> What is the single-borrower exposure limit today?

Measured retrieval in [`results/example_retrieval.json`](results/example_retrieval.json) ranked this passage first:

> Clause 4.1 of Credit Exposure Limits Policy version 3.0: the single-borrower exposure limit is 7.5 percent of Common Equity Tier 1 capital.

The date filter keeps version 3.0 and drops versions 1.0 (8.0 percent) and 2.0 (10.0 percent). Rank 2 in that run was a November 2025 committee minute that records the *then* 10.0 percent limit. That minute is a current document, so the date filter does not hide it. A generated answer must still cite the current clause, and the citation check rejects a number that is not in the cited passage.

## Architecture

```mermaid
flowchart LR
  Q[Question plus role and date] --> F[Role and date filter]
  F --> B[BM25]
  F --> V[Qdrant vectors]
  B --> RRF[Reciprocal rank fusion]
  V --> RRF
  RRF --> RR[Rerank top 20]
  RR --> LLM[OpenRouter cited claims]
  LLM --> C[Citation and number checks]
  C --> A[Answer or refusal]
```

## Quickstart

```bash
docker compose up --build
```

Then open [http://localhost:8000](http://localhost:8000). If port 8000 is already taken, run `HOST_PORT=8010 docker compose up --build` and open that port. Copy [`.env.example`](.env.example) to `.env` and set `OPENROUTER_API_KEY` if you want generated answers. The default compose file keeps reranking on.

Local Python:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python scripts/generate_data.py --seed 42
uvicorn policylens.main:app --reload --port 8000
```

Admin ingest:

```bash
curl -X POST http://localhost:8000/ingest -H "X-Admin-Token: change-me"
```

Ask:

```bash
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"What is the single-borrower exposure limit today?","user_id":"credit_officer","as_of":"2026-12-17"}'
```

Health: `GET /health`.

## Design decisions

- Facts live in [`facts.yaml`](facts.yaml). [`scripts/generate_data.py`](scripts/generate_data.py) turns that file into documents and [`questions_seed.yaml`](questions_seed.yaml) into gold questions. Seed 42 reproduces the same files.
- Documents are split on Markdown headings and `Clause` markers. Each chunk keeps version, effective date, superseded date and access roles.
- Filtering runs before search. A user never scores a passage their role cannot read, and a date keeps only versions in force on that day.
- BM25 (`rank_bm25`) catches exact clause numbers and limit names. Vectors use FastEmbed `BAAI/bge-small-en-v1.5` in Qdrant local mode.
- Reciprocal rank fusion is implemented in [`policylens/fusion.py`](policylens/fusion.py). It uses ranks, because BM25 scores and cosine scores are not on the same scale.
- The top 20 fused hits are reranked with FastEmbed `Xenova/ms-marco-MiniLM-L-6-v2`. Set `ENABLE_RERANK=false` on a small host.
- The top 5 passages go to OpenRouter model `z-ai/glm-5.3:free`, which listed structured JSON output on 16 December 2026.
- A claim is released only if its `chunk_id` was retrieved and every number in the claim appears in that passage. Otherwise the service refuses.
- SQLite stores documents, chunks, users and query logs.

## Limitations

- All scores are on synthetic text. Real policies are longer, messier and less consistent.
- Answer citation and refusal rates are unmeasured until an OpenRouter key is used on the 40 test questions.
- The citation check can be fooled if a wrong claim uses only numbers that also appear in the cited passage, or if a quote is copied from the right passage but the claim misreads it.
- Historical minutes can still retrieve an old limit, because the minute itself is not superseded.
- PDF ingest, sign-up and model training are out of scope.
- Public RBI circulars were not added. RBI allows accurate reproduction with acknowledgement, and this demo stays on synthetic data.

## Tests

```bash
pytest -q
python scripts/evaluate.py
```

CI runs generation, a seed check and pytest on every push.

## Resume lines

Use only the measured search numbers above:

- Built a hybrid search service in FastAPI over 63 synthetic risk documents. Vector recall@5 was 0.973; hybrid recall@5 was 0.986; hybrid with reranking recall@5 was 1.000.
- Added version-aware, role-based filtering. The date filter cut stale or future passages in the top 5 from 45 to 0 on 18 version questions. Restricted passages leaked: 0.
- Correct-refusal rate on unanswerable questions is not filled in, because answer evaluation did not run.

## License

MIT. See [LICENSE](LICENSE).
