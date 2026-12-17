# PolicyLens: Risk Policy Search Build Spec for Cursor

December 2026

PolicyLens answers questions about a bank’s risk policies and shows the exact passage behind each answer. It combines keyword and meaning-based search, respects policy versions and access rights, and says so when the documents hold no answer. It is a proof of concept on synthetic data.

Example: “What is the single-borrower exposure limit today?” PolicyLens returns the current limit, cites the clause, and ignores the older version of the policy.

## Kickoff prompt

Save this spec in an empty folder as `PROJECT_SPEC.md`, open it in Cursor and paste:

> Read PROJECT\_SPEC.md fully. Build it one phase at a time. After each phase, run the tests, show me how to verify it, explain the key code in simple words, commit, and wait for my approval. Generate the synthetic data yourself with a seeded script. Check current docs for libraries and free model IDs. Never invent a result. Every number in the README must come from a file in `results/`. Never commit secrets. At the end, push to my GitHub account `sid-notfound`.

## What companies look for

These risk technology postings ask for some years of experience, so treat them as a guide to skills.

| Asked for | Where PolicyLens shows it |
| --- | --- |
| Python, REST APIs, SQL, testing and CI/CD ([risk technology posting](https://freehire.me/jobs/python-engineer-risk-technology-io-tech-solutions-limited-vfdjlcas)) | FastAPI service, SQLite, pytest, GitHub Actions |
| Java or Python and supporting production systems ([IMC posting](https://freehire.me/jobs/software-engineer-risk-technology-imc-trading-odvp6trq)) | Docker, logging, health check, deployed demo |
| APIs, integrations and relational schema design ([Ares posting](https://jobfound.org/job/ares-management-is-hiring-for-engineer-credittechnology-full-stack-mumbai-metropolitan-region-india-11-december-2026)) | Tables for documents, versions, roles and query logs |

## Synthetic data

Cursor writes a seeded script that turns one fact file, `facts.yaml`, into documents and test questions. Because the facts come first, the right answer to every question is known.

- **Bank:** a made-up one, with no real company or person data.
- **Documents:** about 60 Markdown files covering credit, market, liquidity and operational risk policies, committee minutes and incident reports.
- **Traps:** superseded versions, similar clause numbers, near-identical limits for different products, and restricted files.
- **Questions:** 100 in total, split into a tuning set and a final test set. Include exact clause lookups, reworded questions, version questions, questions with no answer and access violations.

Optionally, add a few public RBI circulars as a small real-world check. Check their terms of use first.

## What to build

1. Split documents by heading and clause, keeping version, effective date and access role.
2. Filter by the user’s role and the policy date before searching.
3. Search two ways: BM25 (`rank_bm25`) for exact terms and vectors (Qdrant local mode) for meaning.
4. Merge the two lists with reciprocal rank fusion, written by you, then rerank the top 20.
5. Send the top 5 passages to a free OpenRouter model and ask for cited claims.
6. Check that each citation was retrieved and that its numbers appear in the passage. Otherwise, refuse or flag the answer.

**Endpoints:** `POST /ask`, `POST /ingest` (admin only), `GET /health`.

**Stack:** Python, FastAPI, SQLite, Docker, and one HTML page. Use small local embedding and reranking models through `fastembed`, so search costs nothing.

**Left out:** PDF scanning, user sign-up, model training, agents.

## Build phases

1. **Data.** Fact file, generator, documents and questions. Done when the same seed gives the same files.
2. **Search.** Chunking, filters, BM25, vectors, fusion, reranker. Done when a restricted user never receives a restricted passage.
3. **Answers.** Model call, citations, checks, refusal.
4. **Proof.** Tests, evaluation script, results table.
5. **Ship.** Web page, Docker, CI, deployment, README, GitHub push.

## Results to report

| Measure | Compare |
| --- | --- |
| Recall@5 and mean reciprocal rank | BM25, vectors, hybrid, hybrid with reranking |
| Superseded passages retrieved | With and without the date filter |
| Restricted passages leaked | Must be zero in the tests |
| Correct citations and correct refusals | 40 final test questions |
| Search time (p50, p95) and memory used | With and without reranking |

Search scores need no model calls. Answer tests do, and free models allow [50 requests a day](https://openrouter.ai/docs/faq) without buying credits. State that all scores come from synthetic data and may be higher than on real documents. Report it if hybrid search does not win.

## Ship to GitHub

Run `gh auth login` yourself and sign in as `sid-notfound`. Then Cursor:

1. Confirms the account with `gh auth status`, and checks that the Git email belongs to it.
2. Adds `.gitignore`, `.env.example` and an MIT licence, and scans the history for keys.
3. Runs `gh repo create sid-notfound/policylens-risk-rag --public --source=. --push`.
4. Confirms that the CI run passes.

The README should cover: one-line summary, demo link, architecture diagram (Mermaid), quickstart with `docker compose up`, example question and answer, design decisions, results table, limitations and a clear synthetic-data notice.

For a free demo, try Render’s free web service. Its memory is small, so if the models do not fit, turn reranking off online and say so in the README. Keep the OpenRouter key in the host’s settings and limit questions per visitor.

## Resume and interviews

Fill these only with measured values:

- Built a hybrid search service in FastAPI over \[N\] synthetic risk documents, improving recall@5 from \[X\] to \[Y\] over vector search alone.
- Added version-aware, role-based filtering and citation checks, with \[Z\]% correct refusals on unanswerable questions.

Be ready to explain how BM25 works, why fusion uses ranks instead of scores, why filtering comes before search, how you chose chunk sizes and where the citation check can still be fooled.
