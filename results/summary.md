# PolicyLens evaluation results

All scores come from synthetic Harborline Bank documents.

## Search

| Method | Recall@5 | MRR | p50 ms | p95 ms |
| --- | ---: | ---: | ---: | ---: |
| bm25 | 0.986 | 0.930 | 15.9 | 19.6 |
| vector | 0.973 | 0.885 | 15.6 | 19.1 |
| hybrid | 0.986 | 0.952 | 15.4 | 19.5 |
| hybrid_rerank | 1.000 | 0.934 | 81.4 | 96.2 |

## Version filter

- With date filter: 0 stale or future passages in top 5 across 18 version questions.
- Without date filter: 45 stale or future passages in top 5 across 18 version questions.

## Access

- Restricted passages leaked: 0

## Memory

- Max RSS: 433.5 MB
- Rerank enabled: True

## Answers on the 40-question test set

- Correct citations: 27 / 27
- Correct refusals: 13 / 13
- Model: gemini-3.5-flash-lite
