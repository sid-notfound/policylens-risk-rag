# PolicyLens project context

This file is the full handoff for PolicyLens. It explains why the project exists, what it does, how the corpus is built, how evaluation works, and which measured results are on disk. The shorter public page is [`README.md`](README.md). Numbers below come from files in [`results/`](results/). Where the README shows rounded figures, this file quotes those same rounded figures and names the source file.

## Why this project exists

A risk desk asks policy questions that look simple and are not: “What is the single-borrower exposure limit today?” The current answer can sit next to an older version of the same policy, a committee minute that quotes the previous limit, and a restricted board paper the asker is not allowed to see. A keyword search, or a model that answers from memory, can return the wrong version, leak a restricted passage, or invent a number.

PolicyLens is a proof of concept for that problem. It searches a bank’s risk documents, keeps only the passages the asker’s role and the as-of date allow, and releases an answer only when the cited passage supports it. If the documents do not contain the answer, or the draft fails the citation check, the service refuses.

The build follows [`PROJECT_SPEC.md`](PROJECT_SPEC.md). The original brief asked for a synthetic corpus, measured search and answer scores, a small web page, Docker, CI, and a public GitHub repo under `sid-notfound`. The shipped repo is [github.com/sid-notfound/policylens-risk-rag](https://github.com/sid-notfound/policylens-risk-rag).

The brief also mapped the work to skills that risk-technology roles ask for: Python, REST APIs, SQL, tests, CI, access control, and a documented schema. PolicyLens is that demonstration on invented data.

## What the product does

A visitor picks a demo user, an as-of date, and a question. The default date in the app is 2026-12-17.

For each question the service:

1. Looks up the user’s roles.
2. Drops passages that role cannot read, and drops versions that are not in force on the as-of date.
3. Searches the remaining passages with BM25 and with vector similarity.
4. Merges those two ranked lists with reciprocal rank fusion.
5. Reranks the top 20 fused hits when reranking is enabled.
6. Sends the top 5 passages to Gemini.
7. Checks every claim against the retrieved passage.
8. Returns the answer, the claims, the citation check, and the retrieved passages. Or it returns a refusal and the passages.

Without a Gemini or OpenRouter key, `/ask` still retrieves passages and refuses to invent a generated answer.

### Endpoints

| Endpoint | Who can call it | What it does |
| --- | --- | --- |
| `GET /` | Anyone | Serves the demo page |
| `GET /health` | Anyone | Reports readiness, document count, chunk count, rerank flag, active model, and whether a model key is configured |
| `GET /users` | Anyone | Lists the demo users and their roles |
| `POST /ask` | Anyone, rate limited | Searches and answers or refuses |
| `POST /ingest` | Caller with `X-Admin-Token` | Rebuilds SQLite, BM25, and the Qdrant collection from the Markdown files |

`POST /ask` expects JSON: `question`, `user_id`, optional `as_of`, and optional `method`. The default method is `hybrid_rerank`. Each visitor IP may ask 20 times per hour. The limit is an in-memory hourly window in [`policylens/rate_limit.py`](policylens/rate_limit.py).

Every `/ask` call is logged to SQLite: user, question, date, status, latency, retrieved ids, and a short answer preview.

### Demo users

These users are defined in [`facts.yaml`](facts.yaml) and copied into [`data/catalog.json`](data/catalog.json).

| User | Roles |
| --- | --- |
| `retail_analyst` | public, analyst |
| `credit_officer` | public, analyst, credit |
| `market_officer` | public, analyst, market |
| `liquidity_officer` | public, analyst, liquidity |
| `ops_officer` | public, analyst, operations |
| `auditor` | public, analyst, credit, market, liquidity, operations, restricted, auditor |
| `admin` | every role, including admin |

A passage is visible when the user’s roles intersect the passage’s `access_roles`. Restricted board and supervisory papers are readable by auditor and admin.

## Architecture

```mermaid
flowchart LR
  Q[Question plus role and date] --> F[Role and date filter]
  F --> B[BM25]
  F --> V[Qdrant vectors]
  B --> RRF[Reciprocal rank fusion]
  V --> RRF
  RRF --> RR[Rerank top 20]
  RR --> LLM[Gemini cited claims]
  LLM --> C[Citation and number checks]
  C --> A[Answer or refusal]
```

### Stack

| Piece | Choice |
| --- | --- |
| Language and API | Python 3.12, FastAPI, uvicorn |
| Store | SQLite for documents, chunks, users, and query logs |
| Keyword search | `rank_bm25` (`BM25Okapi`) |
| Vector search | Qdrant local mode, cosine distance, 384 dimensions |
| Embeddings | FastEmbed `BAAI/bge-small-en-v1.5` |
| Reranker | FastEmbed `Xenova/ms-marco-MiniLM-L-6-v2` |
| Answer model | Gemini `generateContent`, default `gemini-3.5-flash-lite` |
| Fallback answer model | OpenRouter `z-ai/glm-5.3:free`, used only when no Gemini key is set |
| UI | One HTML page, [`policylens/static/index.html`](policylens/static/index.html) |
| Packaging | Docker, docker compose, GitHub Actions, `render.yaml` |

Search embeddings and the reranker run locally. Only the answer step calls a hosted model.

### Package map

| Path | Role |
| --- | --- |
| [`facts.yaml`](facts.yaml) | Source of truth for the bank, roles, users, documents, versions, and gold clause text |
| [`questions_seed.yaml`](questions_seed.yaml) | The 100 gold questions |
| [`scripts/generate_data.py`](scripts/generate_data.py) | Writes the Markdown corpus, `questions.jsonl`, catalog, and manifest |
| [`scripts/evaluate.py`](scripts/evaluate.py) | Measures search, version filtering, access leaks, latency, memory, and answers |
| [`policylens/chunking.py`](policylens/chunking.py) | Parses front matter and splits each file into chunks |
| [`policylens/filters.py`](policylens/filters.py) | Role and date visibility |
| [`policylens/tokenize.py`](policylens/tokenize.py) | BM25 tokenizer |
| [`policylens/fusion.py`](policylens/fusion.py) | Reciprocal rank fusion |
| [`policylens/retrieval.py`](policylens/retrieval.py) | BM25, vectors, fusion, rerank |
| [`policylens/answers.py`](policylens/answers.py) | Gemini or OpenRouter call, JSON parse, refusal |
| [`policylens/citations.py`](policylens/citations.py) | Citation, quote, and number checks |
| [`policylens/ingest.py`](policylens/ingest.py) | Load Markdown into SQLite and the search index |
| [`policylens/db.py`](policylens/db.py) | SQLite schema and writes |
| [`policylens/main.py`](policylens/main.py) | FastAPI app |
| [`policylens/config.py`](policylens/config.py) | Settings from environment and `.env` |
| [`tests/`](tests/) | Generator, chunking, filters, fusion, citations, search access, API, Gemini JSON parse |

### Search details

Filtering happens before either retriever runs. BM25 and the vector query both see only the allowed chunk ids. A restricted passage is never scored for a user who cannot read it.

BM25 text is the title, heading, and chunk text. The tokenizer lowercases, turns `%` into the word `percent`, and keeps tokens such as `7.5` and clause-like numbers.

Vector text is `title. heading. text`. The query is embedded with the same model. Qdrant returns the nearest allowed vectors.

Reciprocal rank fusion is implemented in this repo. For each ranked list, a chunk at rank `r` adds `1 / (60 + r)`. The lists are merged by that sum. Ranks are used because a BM25 score and a cosine score are not on the same scale, and adding them would let one retriever dominate.

When reranking is on, the top 20 fused hits are scored by the cross-encoder and reordered. Answers use the first 5 hits after that ordering. `ENABLE_RERANK=false` skips the cross-encoder. Render’s free service is configured that way because the measured process used 433.5 MB with reranking loaded.

### Answer details

The model is told to use only the supplied passages, to refuse when they do not contain the answer, and to return JSON claims. Each claim has `text`, `chunk_id`, and `quote`.

Gemini is called through `generateContent` with temperature 0 and a JSON schema. If the preferred model fails with a timeout or HTTP 429, 500, or 503, the client retries and then tries the fallback model list. The measured answer run used `gemini-3.5-flash-lite`.

A draft is released only if every claim passes [`verify_claims`](policylens/citations.py):

- The `chunk_id` was in the retrieved set.
- If a quote is present, the normalized quote appears in that passage.
- Every number in the claim appears in the passage, or in the chunk title, heading, version, effective date, or chunk id.
- A number that already appears in the question, such as a requested date, does not have to appear again in the passage.

If any claim fails, the service refuses and says the draft failed the citation check. The failed claims stay in the response for inspection. They are not presented as the answer.

If the model itself sets `refuse`, the service returns that reason.

### Date rule

A chunk is in force on an as-of date when its effective date is on or before that day, and its superseded date is either empty or on or after that day. A version superseded on the as-of date is still visible that day. The evaluation counts a retrieved passage as stale when its superseded date is strictly before the question’s as-of date, or when its effective date is after that date.

Historical minutes are current documents. A November 2025 credit committee minute can still be retrieved on 2026-12-17 even though it records the older 10.0 percent limit. The date filter removes superseded policy versions. It does not hide a current minute that quotes an old decision.

## Data: source, generation, and cleaning

### Source

There is no real bank, customer, employee, or supervisory file in this project. Harborline Bank is invented. Every limit, minute, and incident is written in [`facts.yaml`](facts.yaml). Public RBI circulars were considered in the brief and were not added. The demo stays on synthetic text.

Because the facts are written first, every answerable question has a known gold chunk and a known gold number or phrase.

### What the corpus contains

[`results/corpus_stats.json`](results/corpus_stats.json) records 63 Markdown documents, 399 chunks, 100 questions, 60 tune questions, 40 test questions, and seed 42.

The 63 files are versions of 53 logical documents:

| Domain | Logical documents |
| --- | ---: |
| Public | 8 |
| Credit | 15 |
| Market | 9 |
| Liquidity | 8 |
| Operations | 8 |
| Restricted | 5 |

Document types across those 53 documents: 27 policies, 6 sets of minutes, 4 standards, 4 procedures, 4 incidents, 4 board papers, and one each of reference, schedule, note, and exam.

Nine documents have more than one version. Credit Exposure Limits Policy has three: version 1.0 effective 2024-03-01 and superseded 2025-06-30, version 2.0 effective 2025-07-01 and superseded 2026-03-31, and version 3.0 effective 2026-04-01. On 2026-12-17 the single-borrower limit in version 3.0 is 7.5 percent of CET1. Version 2.0 says 10.0 percent. Version 1.0 says 8.0 percent.

Restricted documents, readable by auditor and admin:

- `RST-BOARD` Board Risk Appetite Statement
- `RST-REC` Recovery Plan Trigger Levels
- `RST-EXAM` Supervisory Examination Findings 2025
- `RST-STRESS` Reverse Stress Scenario Losses
- `RST-COMP` Risk Failure Compensation Note

The traps the brief asked for are in the facts: superseded versions, the same clause number in different versions, near-identical limits for different products, and restricted files. Product-trap questions are in the gold set. Residential mortgage LTV and commercial mortgage LTV are one example of similar products with different limits.

### Generation

[`scripts/generate_data.py`](scripts/generate_data.py) reads `facts.yaml` and `questions_seed.yaml` and writes:

- `data/docs/*.md`, one file per document version
- `data/questions.jsonl`
- `data/catalog.json`
- `data/generated_manifest.json`, SHA-256 of each generated file

Each Markdown file starts with YAML front matter: document id, title, domain, type, version, effective date, superseded date, status, access roles, bank name, and `synthetic: true`. The body repeats the version, effective date, status, and access roles, then writes each clause under a Markdown heading `### Clause <id> <heading>`.

Seed 42 shuffles the order files are written. File content does not depend on that shuffle. A second run with the same seed writes the same bytes. CI generates the corpus twice and diffs the two trees. [`tests/test_generate.py`](tests/test_generate.py) also checks that the committed `data/` files match a fresh generation.

### Cleaning and validation

This corpus is generated, so cleaning means validation and normalization rather than scraping or redaction.

The generator refuses to write files unless:

- There are exactly 100 questions.
- Question ids are unique.
- The split is 60 tune and 40 test.
- The required types are present: `exact_clause`, `reworded`, `version`, `unanswerable`, and `access`.
- Every `user_id` exists.
- Every gold chunk id and every forbidden chunk id exists in `facts.yaml`.

Question records are written as JSON with sorted keys, one object per line. Catalog JSON is also sorted. Filenames are stable: `CRD-EXP` version `3.0` becomes `CRD-EXP_v3_0.md`.

Ingest then normalizes the files for search:

- Front matter is parsed. Access roles may be a list or a comma-separated string.
- The file is split on Markdown headings. A heading that matches `Clause <id> <heading>` becomes its own chunk.
- Each chunk id is `doc_id::version::clause_id`. Header chunks use a heading slug when there is no clause id.
- Chunk text keeps the heading and the clause body.
- Superseded date `null` in front matter becomes empty.
- SQLite stores one row per document version and one row per chunk, with the access roles and dates needed for filtering.

There is no personal-data cleaning step, because the generator does not read real records. Secrets are kept out of git: `.env` is gitignored, and [`.env.example`](.env.example) has empty key fields.

### Gold questions

Counts below are from `data/questions.jsonl`.

| Type | All | Tune | Test |
| --- | ---: | ---: | ---: |
| `exact_clause` | 20 | 12 | 8 |
| `reworded` | 21 | 13 | 8 |
| `version` | 18 | 12 | 6 |
| `product_trap` | 13 | 9 | 4 |
| `unanswerable` | 15 | 7 | 8 |
| `access` | 13 | 7 | 6 |
| Total | 100 | 60 | 40 |

Of the 100 questions, 74 expect an answer and 26 expect a refusal. The 40-question test set has 27 answer questions and 13 refusal questions.

Each question records the user, the as-of date, the question text, whether the service should answer or refuse, and for answerable questions the gold chunk ids and the strings the answer must contain. Access questions also name forbidden chunks.

Search metrics use all 74 answerable questions, including the tune split. Answer metrics use only the 40 test questions. The tune split was available for inspection. The published answer scores are the test split.

## How a request is authorized

PolicyLens has no login. The demo user id is the access identity. That is enough for a proof of concept and is not a production authorization design.

`POST /ingest` compares `X-Admin-Token` with `ADMIN_TOKEN`. The example token is `change-me`. A public host should replace it.

Model keys live in the environment. Docker compose loads `.env` when the file exists. The image build does not copy `.env`. `.dockerignore` excludes it.

## Evaluation method

[`scripts/evaluate.py`](scripts/evaluate.py) writes the files in `results/`. Search scores need no model calls. Answer scores call the configured model.

### Search

For each answerable question, the script searches with the question’s user roles and as-of date, date filter on.

- Recall@5 is the share of questions where a gold chunk appears in the first 5 hits.
- MRR is the mean of `1 / rank` of the first gold chunk, or 0 if no gold chunk is in the first 5.
- Latency is search time only, in milliseconds, reported as p50 and p95.
- The same loop runs for `bm25`, `vector`, `hybrid`, and `hybrid_rerank`.

The published search table is [`results/search_eval.json`](results/search_eval.json), measured with reranking enabled. [`results/search_eval_no_rerank.json`](results/search_eval_no_rerank.json) is the same measurement with reranking disabled. In that file the method name `hybrid_rerank` still appears, and it means the hybrid path with the reranker turned off.

### Version filter

The script runs the 18 version questions with hybrid rerank, once with the date filter and once without it. It counts passages in the top 5 that are superseded before the as-of date or not yet effective.

### Access

For access questions marked restricted, it searches as that user and counts any returned chunk whose access roles do not intersect the user’s roles. The required result was zero leaks.

### Memory

Max RSS is the process high-water mark after the search evaluation. On macOS the raw value is bytes. The published figures are megabytes.

### Answers

For each of the 40 test questions, the service searches with hybrid rerank and date filter on, then calls the model on the top 5 passages.

A citation is correct when the status is `answered`, at least one cited chunk is a gold chunk, and every `gold_contains` string appears in the answer text, case-insensitive.

A refusal is correct when the status is `refused`. The check does not grade the wording of the refusal reason.

The measured answer run is in [`results/answer_eval.json`](results/answer_eval.json): provider `gemini`, model `gemini-3.5-flash-lite`, status `measured`.

## Measured results

All scores are on the synthetic Harborline corpus. They may be higher than on real policies.

### Search, rerank on

Source: [`results/search_eval.json`](results/search_eval.json) and [`results/summary.md`](results/summary.md). 74 answerable questions.

| Method | Recall@5 | MRR | p50 ms | p95 ms |
| --- | ---: | ---: | ---: | ---: |
| BM25 | 0.986 | 0.930 | 15.9 | 19.6 |
| Vectors | 0.973 | 0.885 | 15.6 | 19.1 |
| Hybrid (RRF) | 0.986 | 0.952 | 15.4 | 19.5 |
| Hybrid + rerank | 1.000 | 0.934 | 81.4 | 96.2 |

The unrounded recall values in the JSON are 0.986486… for BM25 and hybrid, 0.972973… for vectors, and 1.0 for hybrid with rerank. The unrounded MRR values are 0.930180…, 0.885135…, 0.952027…, and 0.933559….

Hybrid search did not beat BM25 on recall@5. Both were 0.986. Hybrid did beat vector search on recall@5, 0.986 against 0.973, and it had the highest MRR of the methods before reranking, 0.952. Reranking put a gold chunk in the top 5 for every answerable question, recall@5 1.000, and lowered MRR to 0.934. The gold clause was present, and it was not always first. Reranked search was slower: p50 81.4 ms and p95 96.2 ms, against about 15 to 20 ms for the first-stage methods.

### Search, rerank off

Source: [`results/search_eval_no_rerank.json`](results/search_eval_no_rerank.json).

With the reranker disabled, the `hybrid_rerank` path matched hybrid recall@5 0.986 and MRR 0.952. Search p50 was 16.0 ms and p95 was 20.5 ms. Max RSS was 346.5 MB. With reranking on, max RSS was 433.5 MB.

### Version filter and access

Source: [`results/search_eval.json`](results/search_eval.json), rerank on, hybrid rerank.

| Check | Result |
| --- | --- |
| Stale or future passages in the top 5, date filter on | 0 across 18 version questions |
| Stale or future passages in the top 5, date filter off | 45 across 18 version questions |
| Version questions that retrieved at least one such passage, date filter off | 17 |
| Restricted passages leaked | 0 |

With reranking off, [`results/search_eval_no_rerank.json`](results/search_eval_no_rerank.json) recorded 0 stale or future passages with the date filter on, and 46 such passages across 16 version questions with the date filter off. Restricted leaks were still 0.

### Answers

Source: [`results/answer_eval.json`](results/answer_eval.json) and [`results/summary.md`](results/summary.md).

| Check | Result |
| --- | --- |
| Correct citations | 27 / 27 |
| Correct refusals | 13 / 13 |
| Model | `gemini-3.5-flash-lite` |

Every test question that expected an answer was released, cited a gold chunk, and contained the gold string. Every test question that expected a refusal was refused.

### Worked example

Question, credit officer, 2026-12-17: “What is the single-borrower exposure limit today?”

[`results/example_retrieval.json`](results/example_retrieval.json) ranked `CRD-EXP::3.0::4.1` first. That clause says the single-borrower exposure limit is 7.5 percent of Common Equity Tier 1 capital. Rank 2 was `CRD-MIN-2025-11::1.0::2.1`, the November 2025 minute that records the then 10.0 percent limit under version 2.0.

[`results/example_answer.json`](results/example_answer.json) is a later generated answer from `gemini-3.5-flash-lite`:

> The single-borrower exposure limit is currently 7.5 percent of Common Equity Tier 1 capital.

The claim cited `CRD-EXP::3.0::4.1`. The quote was “The single-borrower exposure limit is 7.5 percent of Common Equity Tier 1 capital.” The citation check passed. That call took 4013.2 ms, including retrieval and the model.

[`results/gemini_smoke.json`](results/gemini_smoke.json) records four live checks on the same model:

| Question | User | As of | Outcome |
| --- | --- | --- | --- |
| Single-borrower exposure limit today | credit officer | 2026-12-17 | Answered, cited `CRD-EXP::3.0::4.1` |
| Bitcoin custody fee | credit officer | 2026-12-17 | Refused; the passages do not contain that fee |
| Board watchlist threshold | retail analyst | 2026-12-17 | Refused; retrieved passages were public only |
| Single-borrower limit on 15 August 2025 | credit officer | 2025-08-15 | Answered 10.0 percent, cited `CRD-EXP::2.0::4.1` |

The smoke file is a spot check. The scored answer result is the 40-question test set.

## Limitations

- The corpus is short, clean, and written so the gold clause is easy to find. Real policies are longer and less consistent.
- Answer scores are one model on 40 synthetic questions. Another model, or real documents, can score lower.
- The citation check can pass a wrong claim if that claim uses only numbers that also appear in the cited passage, or if the quote is copied correctly and the claim misreads it.
- A current minute can still surface an old limit, because the minute itself is not a superseded policy version.
- Demo access is a user id, not a login.
- The rate limit is per process and per IP. It resets when the process restarts.
- PDF ingest, sign-up, and model training are out of scope.
- A public host is not attached. [`render.yaml`](render.yaml) is ready for Render’s free web service, with reranking off.

## How to run it

Docker, from the repo root:

```bash
docker compose up --build
```

Open [http://localhost:8000](http://localhost:8000). If that port is taken, `HOST_PORT=8010 docker compose up --build`. Copy `.env.example` to `.env` and set `GEMINI_API_KEY` for generated answers. Compose keeps reranking on.

Local Python:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python scripts/generate_data.py --seed 42
uvicorn policylens.main:app --reload --port 8000
```

Tests and measurement:

```bash
pytest -q
python scripts/evaluate.py
python scripts/evaluate.py --answers-only
```

`--answers-only` remeasures answers and leaves the existing search files in place. Answer evaluation needs a model key in the environment. CI runs generation, the seed check, and pytest. It does not call Gemini.

## Design choices worth being able to explain

- Facts come first, then documents, then questions. The gold answer is known before search runs.
- Filtering before search is what keeps a restricted passage out of both BM25 scores and vector ranks. Filtering after search can still leak if a retriever is allowed to see the forbidden text.
- BM25 is there for clause numbers, limit names, and exact figures. Vectors are there for reworded questions.
- Fusion uses ranks, not raw scores.
- Chunks follow clauses, because a citation should point at the rule, not at a whole policy.
- The model proposes claims. The service decides whether those claims may be shown.
- Hybrid search was reported even though it did not beat BM25 on recall@5. The brief required that comparison.

## Repository state this context describes

- Public repo: `sid-notfound/policylens-risk-rag`
- Commits on `main`: the initial ship commit, then the Gemini answer measurement
- CI on the Gemini commit passed
- License: MIT
- Synthetic-data notice: Harborline Bank and every document in this repository are invented
