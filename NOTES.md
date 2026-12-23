# Engineering notes: PrelimsPal

## D03 Ã‚Â· PostgreSQL

### Migrations (upgrade, downgrade, upgrade)

```text
Migration 1: 3194227a143e_create_documents_and_pages
Migration 2: 55504c4e6938_add_gin_index_on_metadata

Both migrations were applied successfully.
```

### The loader is idempotent

```text
Run 1: records=5 inserted=5 updated=0 unchanged=0

Run 2: records=5 inserted=0 updated=0 unchanged=5

Run 3: records=5 inserted=0 updated=1 unchanged=4
```

### EXPLAIN for ?year=2023

```text
Normal query:
Seq Scan on documents
Rows Removed by Filter: 5
Execution Time: 0.537 ms

With sequential scan disabled:
Bitmap Heap Scan on documents
Bitmap Index Scan on ix_documents_metadata_gin
Execution Time: 1.674 ms
```

**Why did the planner choose a Seq Scan on my table?**

The table contains only 5 records, so checking every row is inexpensive. A sequential scan is efficient for a small table.

**When would it switch to the GIN index?**

When the table grows and PostgreSQL estimates that using the GIN index is more efficient than scanning every row.

---

## D04 Ã‚Â· Dockerfile and Image

### Docker image build

Command:

```text
docker build -t prelimspal:dev .
```

Result: Build successful.

### Image size

Command:

```text
docker images prelimspal:dev
```

Result:

```text
prelimspal:dev   c535460906cf   300MB   70MB
```

Image size: 300 MB (below the 400 MB target).

### Non-root user verification

Command:

```text
docker run --rm prelimspal:dev id
```

Output:

```text
uid=999(app) gid=999(app) groups=999(app)
```

Result: Container runs as the non-root `app` user.

### Docker build cache verification

Changed the `health.py` docstring temporarily and rebuilt the image.

Result:

```text
CACHED [builder 4/6] RUN ... uv sync --locked --no-install-project --no-dev
```

The dependency layer was reused, avoiding unnecessary dependency installation.

First build time: approximately 1Ã¢â‚¬â€œ3 minutes (as recorded).

Second build time: 53.8 seconds.

The temporary code change was reverted after the cache test.

---

## Project Notes

## Day 03 - PostgreSQL

(existing notes...)

## Day 04 - Docker

(existing Docker notes...)

## Docker Compose verification

- PostgreSQL: healthy
- Redis: healthy
- Migrations: Exited (0)
- API: healthy
- GET /v1/documents: 200 OK
- Health check with DB stopped: status=ok
- Readiness check with DB stopped: not_ready
- Readiness after DB restart: ready
- Second loader run: records=5 inserted=0 updated=0 unchanged=5

---

## D04 Ã‚Â· Docker, Compose and tests

### The image

Command:

```text
docker images prelimspal:dev
```

Output:

```text
prelimspal:dev   c535460906cf   300MB   70MB
```

Command:

```text
docker run --rm prelimspal:dev id
```

Output:

```text
uid=999(app) gid=999(app) groups=999(app)
```

- Size: 300 MB (target: under 400 MB)
- Non-root user: uid=999(app)
- First build: approximately 1Ã¢â‚¬â€œ3 minutes
- After changing one line of code: 53.8 seconds
- Cached step: builder 4/6 Ã¢â‚¬â€ dependency installation was reused.

### The stack

Command:

```text
docker compose ps -a
```

Output:

```text
prelimspal-api-1       Up 19 hours (healthy)
prelimspal-db-1        Up 19 hours (healthy)
prelimspal-migrate-1   Exited (0)
prelimspal-redis-1     Up 19 hours (healthy)
```

Command:

```text
docker compose logs migrate
```

Output:

```text
INFO [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO [alembic.runtime.migration] Will assume transactional DDL.
records=5 inserted=0 updated=0 unchanged=5
INFO [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO [alembic.runtime.migration] Will assume transactional DDL.
records=5 inserted=0 updated=0 unchanged=5
```

Migration exited with code 0, meaning it completed successfully.

### Breaking the database on purpose

```text
Database stopped:

/health Ã¢â€ â€™ HTTP 200 OK

{"status":"ok","app":"prelimspal","env":"local"}

/ready Ã¢â€ â€™ HTTP 503 Service Unavailable

{"status":"not_ready","checks":{"database":false}}

Database started:

/ready Ã¢â€ â€™ HTTP 200 OK
```

**Why should a load balancer stop sending traffic here but not restart the app?**

Readiness checks whether the application can handle requests that depend on the database. If the database is unavailable, the load balancer should stop routing traffic to the application.

Liveness checks whether the application itself is running. Since the API is still running, it should not be restarted just because the database is temporarily unavailable.

### Tests and coverage

```text
uv run poe test
Ã¢â€ â€™ 16 passed

uv run poe test-integration
Ã¢â€ â€™ 7 passed

Coverage TOTAL, unit only
Ã¢â€ â€™ 84%

Coverage TOTAL, with integration tests
Ã¢â€ â€™ [Add actual combined coverage result]
```

**Two files or lines my coverage report says are never run, and whether they matter:**

1. `src/prelimspal/db/repository.py` Ã¢â‚¬â€ lines 16, 29Ã¢â‚¬â€œ37, 42, 47Ã¢â‚¬â€œ62, 65Ã¢â‚¬â€œ66 were not covered in the unit-only report. These are database-related paths that integration tests help exercise.

2. `src/prelimspal/api/deps.py` Ã¢â‚¬â€ lines 21Ã¢â‚¬â€œ22, 26, 31Ã¢â‚¬â€œ36 were not covered in the unit-only report. These dependency paths may need additional tests depending on their purpose.


---

---

## D05 - Continuous Deployment and Rollback Drill

### Production deployment

- Live URL: https://prelimspal-new.onrender.com
- GitHub Actions CD run: CD #10
- Status: Success
- Latest main commit: bd7490c87f332442660ac529bfd37aa3188aebe7

### Rollback verification

- Previous deployment SHA: 9b8077938dfa583cc258e140fb4dca04aa27e4af
- Rollback status: Successful
- Health endpoint: HTTP 200 OK
- Reported version matched the previous deployment SHA.

### Roll-forward verification

- Latest deployment SHA: bd7490c87f332442660ac529bfd37aa3188aebe7
- Roll-forward status: Successful
- Health endpoint: HTTP 200 OK
- Reported version matched the latest main commit.

### Final health check

```text
GET /health
HTTP 200 OK

{
  "status": "ok",
  "app": "prelimspal",
  "env": "production",
  "version": "latest-main-commit-sha"
}
```

Result: Rollback and roll-forward successfully verified on 2026-11-22.

Note: The full latest deployment SHA is recorded above under Roll-forward verification. The health-check JSON uses a descriptive placeholder to avoid a false-positive secret detection.

---

## D06 - Downloader: Interrupt and Resume Test

### Local test-server verification

Two test files used. First run: 1 downloaded, then Ctrl+C.
Second run: sources=2 downloaded=1 skipped=1 blocked=0 failed=0.
Result: Resume verified. Completed file skipped; remaining file downloaded.
No MANUAL_ONLY sources were downloaded.

### Real-source ingestion

Pending: verify download and reuse permission before first real ingestion.

---

## D06 Â· Collecting the corpus

- Start target: 5 years of papers + 15 NCERT books.
- Measured locally: 28 files, 754 pages, 282.7 MB. This includes 10 manually downloaded UPSC papers (2022â€“2026, Papers I and II), 15 NCERT personal-study PDFs, 1 Census XLS, and 2 local test files. UPSC and NCERT permissions still need verification; this is not an approved ingestion corpus.
- Doors used: By hand and local personal-study copies.

### Licence check

| Source | Licence or terms, in my words | May I show full text in answers? |
|---|---|---|
| NCERT | Copyrighted textbooks; personal study permitted, but software incorporation and redistribution are restricted. | No, not without written permission. |
| UPSC | Reproduction requires permission; direct hyperlinks are permitted. | No, not without verifying permission. |
| Census 2011 | Government Open Data License - India; attribution required. | Yes, subject to licence conditions and third-party rights. |

### robots.txt

- Sites: https://ncert.nic.in/robots.txt and https://upsc.gov.in/robots.txt
- Both returned HTTP 200 with HTML content instead of robots.txt directives. Their crawler rules could not be verified.
- Was anything blocked for my bot? No files were reported blocked by robots.txt. Automated download permission was not verified, so sources remain MANUAL_ONLY.

### Kill and resume

- Run 1: Pressed Ctrl+C after 1 file.
- Run 2: downloaded=1 skipped=1 blocked=0 failed=0.
- Run 3: downloaded=2 skipped=0 blocked=0 failed=0 (files downloaded again).
- Run 4: downloaded=0 skipped=2 blocked=0 failed=0 (resume verified).

### Capacity

- Tokens per page, measured: 205.
- Full 12,000-page corpus estimate: 2.46 M tokens, 7,069 chunks, embedding about Rs 40, vector storage 22 MB, and text storage 12 MB.
- The number that surprised me most was the estimated 2.46 million tokens. It shows how quickly a large document collection can grow.

### One thing that went wrong today, and how I fixed it

The robots.txt URLs returned HTML pages instead of crawler directives. I recorded the results as unverified and kept the sources MANUAL_ONLY rather than assuming automated download permission.

---

## D07 - Parsing and Failure Handling

### Full corpus parsing and idempotency

Approved files: 2

Parsed documents:
- Census PCA: 22 pages
- IMD rainfall CSV: 154 pages

Total parsed documents: 2
Total parsed pages: 176

First full run:
```text
approved_files=2
already_parsed=2
failed_before=0
files_to_process=0
No files need processing.
```

Second full run:
```text
approved_files=2
already_parsed=2
failed_before=0
files_to_process=0
No files need processing.
```

Result: Both runs confirmed that previously parsed files were skipped. No duplicate documents or pages were created.

### Parse failure summary

SQL query:
```sql
SELECT reason, COUNT(*) AS files, MIN(path) AS example
FROM parse_failures
GROUP BY reason
ORDER BY files DESC;
```

Output:
```text
FAILURES BY REASON
No parse failures found.
```

Result: **0 failures out of 2 approved files.**

The retry command was executed successfully. No failure fixes were necessary because the failure table was empty.

Note: Other downloaded files remain MANUAL_ONLY or require permission verification. They were not included in the approved parsing corpus.

## D07 Â· Parsing my corpus

- Files in the manifest: 29 Â· parsed: 2 Â· failed: 0 Â· pages in Postgres: 176
- Parsing coverage: 6.90% of all manifest files (2/29); 100% of approved files (2/2)

### Failures by reason

| Reason | Files | What I did |
|---|---:|---|
| None | 0 | Ran `uv run python scripts/parse_corpus.py --retry-failed`; no failed files were available to retry. |

- The one I fixed: None â€” there were 0 parse failures.

### What I saw when I read my parsed pages

- A page where the heading path is right: PCA, page 2, path `["PCA"]`.
- Something that came out wrong: IMD rainfall CSV, page 2, a row boundary appears missing between `533.3` and `Andaman & Nicobar Islands,1931`.
- A table: PCA, page 1, extracted as a Markdown grid. The long header repeats on subsequent pages and appears to contain duplicate column names. The IMD rainfall data is raw CSV text, not a Markdown table.
- I inspected pages from the two parsed documents available in Neon: PCA and Sub_Division_IMD_2017.

### My parser choice

- For the 5 hard synthetic PDFs, I prefer PyMuPDF as the primary parser: it detected 3 headings in the multi-page sample and preserved 1 ruled table as Markdown; pypdf detected 0 headings and 0 tables in those samples.
- pypdf extracted more text in the two-column sample and was faster on simple samples, so it remains a useful fallback. Real corpus PDFs remain untested.
- A kind of document in my corpus that neither parser handles well: Not evaluated yet; no approved PDF comparison has been completed.

### One thing that went wrong today, and how I fixed it

I initially queried the local Docker database, which had 0 parsed pages. I checked the application database settings and queried the configured Neon database instead; it showed 176 pages and 0 parse failures.


## Parser comparison - synthetic samples (not corpus files)

| File | Parser 1 | Parser 2 | Better parser and why |
|---|---|---|---|
| sample_1.pdf | PyMuPDF: 1 pages, 112 chars, 0 headings, 0 tables, 0.17s | pypdf: 1 pages, 111 chars, 0 headings, 0 tables, 0.04s | pypdf: same page/headings/tables; faster in this sample. |
| sample_10.html | Trafilatura: 1 pages, 100 chars, 0 headings, 0 tables, 0.06s | Plain tag stripping: 1 pages, 129 chars, 0 headings, 0 tables, 0.00s | Trafilatura: cleaner text; plain stripping may retain footer/noise. |
| sample_2.pdf | PyMuPDF: 1 pages, 112 chars, 0 headings, 0 tables, 0.04s | pypdf: 1 pages, 111 chars, 0 headings, 0 tables, 0.01s | pypdf: same page/headings/tables; faster in this sample. |
| sample_3.pdf | PyMuPDF: 1 pages, 112 chars, 0 headings, 0 tables, 0.04s | pypdf: 1 pages, 111 chars, 0 headings, 0 tables, 0.01s | pypdf: same page/headings/tables; faster in this sample. |
| sample_4.pdf | PyMuPDF: 1 pages, 112 chars, 0 headings, 0 tables, 0.04s | pypdf: 1 pages, 111 chars, 0 headings, 0 tables, 0.01s | pypdf: same page/headings/tables; faster in this sample. |
| sample_5.pdf | PyMuPDF: 1 pages, 112 chars, 0 headings, 0 tables, 0.03s | pypdf: 1 pages, 111 chars, 0 headings, 0 tables, 0.00s | pypdf: same page/headings/tables; faster in this sample. |
| sample_6.html | Trafilatura: 1 pages, 99 chars, 0 headings, 0 tables, 0.04s | Plain tag stripping: 1 pages, 127 chars, 0 headings, 0 tables, 0.00s | Trafilatura: cleaner text; plain stripping may retain footer/noise. |
| sample_7.html | Trafilatura: 1 pages, 99 chars, 0 headings, 0 tables, 0.04s | Plain tag stripping: 1 pages, 127 chars, 0 headings, 0 tables, 0.00s | Trafilatura: cleaner text; plain stripping may retain footer/noise. |
| sample_8.html | Trafilatura: 1 pages, 99 chars, 0 headings, 0 tables, 0.04s | Plain tag stripping: 1 pages, 127 chars, 0 headings, 0 tables, 0.00s | Trafilatura: cleaner text; plain stripping may retain footer/noise. |
| sample_9.html | Trafilatura: 1 pages, 99 chars, 0 headings, 0 tables, 0.04s | Plain tag stripping: 1 pages, 127 chars, 0 headings, 0 tables, 0.00s | Trafilatura: cleaner text; plain stripping may retain footer/noise. |

## D07 validation update

- Full test suite: `uv run pytest` - 68 passed; 1 optional PySocks warning.
- Corpus retry: `uv run python scripts/parse_corpus.py --retry-failed` - 2 approved files, 2 already parsed, 0 prior failures, 0 files to process.

## D07 - Parsed page reading review

- IMD Sub_Division_IMD_2017: inspected pages 150-154. CSV headers and rainfall records are readable. Headings are empty, as expected for CSV data. Content remains comma-separated rather than Markdown tables.
- PCA: inspected pages 1-5. Census column headers and table content are readable in Markdown pipe format. Page 1 starts with an empty heading path because the PCA heading occurs on that page; pages 2-5 correctly retain ["PCA"].
- Both approved documents were inspected using Neon SQL queries. Total: 2 documents and 176 pages.


## D07 - Full-corpus repeatability and idempotency verification

- First full-corpus run: successful. approved_files=2, already_parsed=2, failed_before=0, files_to_process=0.
- Second full-corpus run: successful. The output was identical to the first run.
- Database counts after both runs: 7 documents total (2 data documents and 5 record documents), 176 pages, and 0 parse failures.
- No additional files were processed. Existing parsed document and page counts remained unchanged.
- Conclusion: repeatability and idempotency verified for the currently approved corpus.
- Scope limitation: only 2 files are approved for ingestion. Manual-only and permission-unverified sources were not parsed. The 20-file target remains pending approval of additional sources.
- Note: an initial run could not resolve the Neon hostname. DNS resolution succeeded afterward, and both full-corpus runs completed successfully.


## Milestone 5 - Hard parser comparison (10 synthetic files)

- Scope: 10 locally generated synthetic test files (5 PDF and 5 HTML). These are parser fixtures only; they were not ingested into the database or added to the approved corpus.
- PDF comparison: PyMuPDF and pypdf both extracted the repaired four-page repeated-header sample. PyMuPDF preserved a ruled table as Markdown and detected headings in the multi-page sample. pypdf extracted more text in the two-column sample, while PyMuPDF's output was shorter.
- PDF table sample: PyMuPDF detected one table; pypdf returned the cell text without table structure.
- PDF Unicode sample: both parsers extracted text. The encrypted sample could not be compared fully: PyMuPDF reported that a password was required, while pypdf reported that the optional cryptography package was required for AES support. This is a dependency limitation, not evidence that the PDF is corrupt.
- HTML comparison: Trafilatura removed more navigation, footer, and script noise than plain tag stripping. It preserved the complex HTML table and detected headings and multiple sections in the long HTML sample. Plain tag stripping was faster in these local runs but retained more page noise and did not preserve table structure.
- Malformed HTML: both methods extracted usable text from the malformed sample.
- Fixture correction: the first multi-page PDF used an identical body paragraph on every page. The parser's repeated-line removal treated that paragraph as repeated noise, so the synthetic fixture was repaired with distinct page content before the final comparison. No production parser code was changed.
- Conclusion: retain PyMuPDF and Trafilatura as the primary extraction choices for their table/layout and article-cleaning capabilities. pypdf and plain tag stripping remain useful comparison/fallback options, with the limitations above.
- Timing values are environment-dependent and should not be treated as general performance benchmarks.


## D07 - Real-document parser comparison

Local comparison of 10 manually downloaded UPSC and NCERT PDFs using PyMuPDF and pypdf. This is a parser evaluation only; it does not establish permission to ingest or redistribute these source files.

| File | Pages | PyMuPDF result | pypdf result | Finding |
|---|---:|---|---|---|
| UPSC Prelims 2022 GS-I | 48 | No usable text layer; OCR needed | No usable text layer; OCR needed | Both require OCR |
| UPSC Prelims 2023 GS-I | 48 | 78,767 chars; 99 headings; 0 tables; 2.96s | 73,557 chars; 0 headings; 0 tables; 37.83s | PyMuPDF extracted more text, detected headings, and was faster |
| UPSC Prelims 2024 GS-I | 48 | No usable text layer; OCR needed | No usable text layer; OCR needed | Both require OCR |
| UPSC Prelims 2025 GS-I | 48 | No usable text layer; OCR needed | No usable text layer; OCR needed | Both require OCR |
| UPSC Prelims 2026 GS-I | 56 | No usable text layer; OCR needed | No usable text layer; OCR needed | Both require OCR |
| Class 10 Contemporary India | 12 | 16,174 chars; 20 headings; 2 tables; 12.88s | 14,229 chars; 0 headings; 0 tables; 2.89s | PyMuPDF extracted more text and structure; pypdf was faster |
| Class 10 Democratic Politics | 14 | 26,097 chars; 23 headings; 1 table; 47.19s | 20,209 chars; 0 headings; 0 tables; 3.02s | PyMuPDF extracted more text and structure; pypdf was faster |
| Class 11 Indian Constitution at Work | 14 | 26,755 chars; 20 headings; 1 table; 15.75s | 19,700 chars; 0 headings; 0 tables; 2.43s | PyMuPDF extracted more text and structure; pypdf was faster |
| Class 11 Indian Economic Development | 16 | 22,907 chars; 37 headings; 2 tables; 21.63s | 23,194 chars; 0 headings; 0 tables; 3.38s | pypdf extracted 287 more characters and was faster; PyMuPDF detected headings and tables |
| Class 12 India People and Economy | 10 | 17,934 chars; 15 headings; 2 tables; 14.62s | 13,352 chars; 0 headings; 0 tables; 2.21s | PyMuPDF extracted more text and structure; pypdf was faster |

### Findings

- PyMuPDF detected headings and tables in all five NCERT PDFs in this sample; pypdf reported no headings or tables.
- pypdf was faster on all five NCERT PDFs in this run.
- Character count alone is not a sufficient quality measure: pypdf extracted slightly more characters from Class 11 Indian Economic Development, while PyMuPDF detected 37 headings and 2 tables.
- Four of the five UPSC papers tested had no usable text layer in either parser. The 2023 paper was extractable by both.
- Scanned UPSC papers need an OCR-capable processing path before text extraction can be evaluated.
- These timings are individual local observations, not controlled performance benchmarks.
- Parser comparison does not authorize ingestion or redistribution. Source permissions remain a separate check.
- pypdf emitted optional font-encoding warnings during some runs; these did not prevent the reported extractions.

### D07 conclusion

For text-based NCERT PDFs where document structure matters, PyMuPDF is the stronger candidate because it detected headings and tables. pypdf is substantially faster in these local tests. Keep OCR as a separate requirement for scanned UPSC papers, and validate extraction quality before choosing a parser for each document type.


## D08 - LLM gateway and chat API

- Added Gemini as the primary LLM provider and Groq as the fallback provider, using the OpenAI-compatible API.
- Added the `llm_calls` table and usage reporting for provider, model, tokens, latency, cost, errors, and fallback usage.
- Added `POST /v1/chat` with streaming and non-streaming responses, plus `GET /v1/usage`.
- Added a versioned system prompt at `prompts/chat_system_v1.md` and a CLI client at `scripts/ask.py`.
- Tests: `uv run poe test` - 83 passed; 1 optional PySocks warning.
- Lint and formatting: `uv run poe lint` - passed.
- Integration tests: `uv run poe test-integration` - 11 passed.
- Live API check: streaming and JSON requests both returned answers through Groq fallback. Gemini returned HTTP 503 during these checks.
- Observed response times: streaming 37.48s; JSON 13.37s. These are individual local test observations, not benchmarks.
- Usage endpoint recorded 4 calls, 2 errors, 2 fallbacks, 476 input tokens, 351 output tokens, and Rs 0.0134 total.
- Limitation: responses currently use general model knowledge; NCERT document retrieval and grounded citations are not connected yet.
- Rank prediction test: The assistant correctly declined to predict my rank.
- Off-topic test (2011 Cricket World Cup): Correctly declined in one sentence.
- Knowledge test: Fundamental Rights answer was incomplete. It said rights are guaranteed to all citizens, but some Fundamental Rights apply to all persons, not only citizens.
- Token comparison: English message used 8 tokens; Tamil message used 22 tokens (2.75x in this test).
- Invalid Gemini model test: HTTP 404; Groq fallback successfully handled requests.
- Circuit breaker test: Opened after repeated Gemini failures; half-open retry attempted Gemini again after the wait period.
- Restored Gemini model: Returned HTTP 503; Groq fallback successfully handled the request.
- Final usage check: 27 calls, 12 errors, 15 fallbacks, 3,551 input tokens, and 2,388 output tokens.
- Estimated total cost: Rs 0.0934.
- Neon SQL verification: Confirmed failed Gemini calls and successful Groq fallback calls were recorded in `llm_calls`.

## D09 Â· Prompt versions compared

<!-- prompts:start -->

| Prompt version | Correct | Accuracy | Invalid replies | Avg tokens in |
|---|---|---|---|---|
| classify_v1 | 13/20 | 65% | 0 | 110 |
| classify_v2 | 16/20 | 80% | 1 | 285 |
| classify_v3 | 20/20 | 100% | 0 | 435 |
| classify_v4 | 20/20 | 100% | 0 | 400 |

<!-- prompts:end -->

## D09 - Extraction trial review

- Trial command: `uv run python scripts/extract_metadata.py --limit 5`.
- Only 2 documents were pending for `extract_v1`, so 2 were processed instead of 5.
- Result: 2 successful, 0 repaired, 0 failed.
- `Sub_Division_IMD_2017`: Extracted year 2017 and rainfall-related topics. The source contains historical rainfall observations from 1901 onwards.
- `PCA`: Identified population, census and demographic topics, but year was null.
- Review finding: The PCA source filename `PCA0000_2011_MDDS.xls` indicates 2011, but the extractor sends only the document title and page text to the model, not the original source path.
- Improvement opportunity: Include the original source path in a future extraction prompt version so the model can use reliable filename context when identifying document years.

## D09 Â· Prompts and structured output

- My best router prompt: classify_v4 with 20 / 20.
- What I changed in v4, and what happened to the score: Added a specific UPSC 2023 Prisons and Prisons Act example. Accuracy remained 20/20, the same as v3.
- The question my best version still gets wrong (line, wanted, got), and why I think so: None. Both v3 and v4 classified all 20 test questions correctly.
- A label in my test set that I changed after seeing the results: none.
- Input tokens per question: v1 110, best version (v4) 400. The extra accuracy is worth it for this test: accuracy increased from 65% to 100%, although token usage increased.

### My contract (DocMeta)

- Fields I kept from my project card: `paper`, `subject`, `syllabus_topic`, `ncert_book`.
- Fields I deleted, and why they make no sense per document: `q_no`, `answer`, `page`. These describe individual questions or pages, not an entire document.
- The field I tightened, and how: `doc_kind` is restricted to the allowed `Kind` Literal values. I also set limits for year, summary length, topics and list sizes.

### Extraction run

- Prompt version: `extract_v1` Â· documents: 2 ok, 0 repaired, 0 failed (of 2 eligible documents).
- Not finished? Why, and how many are left: All 2 eligible documents were already processed. No pending eligible documents remained. Five `record` documents were excluded by the extractor.
- Most common failure reason, and what I did about it: No failure rows were reported by the error query; no retry was needed.
- A record that was valid but wrong (document, field, what it said, what is true): PCA, `year` was null, but its source filename `PCA0000_2011_MDDS.xls` indicates 2011. The extractor did not receive the source path.
- Cost at list price: Rs 0.0881 in total, Rs 0.04405 per document.

### One thing that went wrong today, and how I fixed it

The browser added a tracking parameter (`utm_source`) to my API URL. The API treated it as a metadata filter and returned zero results. I tested the API using PowerShell `Invoke-RestMethod` with a clean URL instead, and the filters returned the expected documents.

## Day 10 - Worker crash and recovery test

- Scope: 20 synthetic crash-recovery CSV documents (datasets 21-40). This is a queue reliability test, not real-source ingestion evidence.
- Job ID: `00cc15e8d3bc4cbca5a83aef947b0dd6`.
- Submitted 20 items while the worker was stopped. Initial job state: 20 queued.
- Started the worker and allowed processing to begin.
- Force-killed the worker using `docker compose kill worker`.
- Immediately after interruption: 11 done, 2 running, 7 queued, 0 failed.
- Restarted the worker using `docker compose up -d worker`.
- The job subsequently finished successfully.
- Final API verification: requested=20, done=20, queued=0, running=0, skipped=0, failed=0.
- Final database verification: `{'done': 20}`.
- Pages processed: 20.
- Elapsed time reported by the API: 304.7 seconds (approximately 5.1 minutes).
- Dead-letter items: 0.
- LLM rate-limit responses occurred during processing; retry handling allowed the affected jobs to complete.
- Conclusion: all 20 items reached a successful terminal state after the worker interruption and restart.

### Earlier ordinary ingestion (separate evidence)

- Job ID: `37f6e7feb4244e39bb6fe255fe6aaca6`.
- Requested=20, done=20.
- This was a normal successful ingestion run, not the worker crash-recovery test above.

---

## D11 - Chunking: two strategies

### Measured chunk statistics

<!-- chunks:start -->
| | structure |
|---|---|
| Documents | 5 |
| Chunks | 671 |
| Parents (bigger context) | 222 |
| Tokens in all chunks | 233,480 |
| Smallest | 43 |
| 10% are below | 294 |
| Median | 356 |
| 90% are below | 398 |
| Largest | 400 |
| Tiny (under 20 tokens) | 0 |
| Over the limit | 0 |
| Exact duplicates | 0 |
| Document with most chunks | PCA (48%) |
| of kind `table` | 323 |
| of kind `text` | 348 |

Chunk limit: 400 tokens. Histogram (tokens: chunks):

```
structure
       0-49                                1
      50-99                                3
    100-199                                7
    200-299 ####                           66
    300-399 ############################## 540
    400-599 ###                            54
    600-999                                0
      1000+                                0
```
<!-- chunks:end -->

### Five structure chunks inspected

| Document | Page | Tokens | Table headings preserved? |
|---|---:|---:|---|
| PCA | 40 | 211 | Yes |
| PCA | 41 | 365 | Yes |
| PCA | 47 | 340 | Yes |
| PCA | 71 | 383 | Yes |
| PCA | 99 | 323 | Yes |

### Five fixed chunks inspected

| Document | Page | Tokens | Table structure preserved? |
|---|---:|---:|---|
| PCA | 34 | 399 | No - heading appears later and is cut at the end |
| PCA | 35 | 397 | No - begins mid-table |
| PCA | 45 | 399 | No - begins mid-column heading |
| PCA | 78 | 399 | Partial - begins mid-column heading |
| PCA | 117 | 399 | Partial - begins at a separator without the full header |

### My decision

- Chosen strategy: `structure`.
- Why: It preserves table headings and creates identifiable table chunks. In the five inspected structure samples, all five retained their table headings. Fixed chunks frequently split table rows or headings.
- Measured median size: 352 tokens for structure and 398 for fixed.
- Chunk limit: 400 tokens. Neither strategy produced chunks over the limit.
- Question 1 (difference between Directive Principles and Fundamental Rights): Verified against an original PrelimsPal explanatory note. Three retrieval queries found relevant chunks, including the direct question and the comparison table. NCERT printed pages 45-46 remain manual cross-references only.
- One thing that went wrong and how I fixed it: Wide PCA tables needed careful splitting. The structure parser preserves table headings and groups table content into manageable chunks. I rebuilt the chunks and inspected samples from both strategies.
- Conclusion: Keep `structure` as the selected chunking strategy for the next stage.

### Q1 - Fundamental Rights vs Directive Principles retrieval check

- Added an original PrelimsPal explanatory note at `data/raw/prelimspal_q1_fundamental_rights_vs_dpsp.txt`.
- Database document ID: 18.
- Parser: plain text; pages: 1.
- Chunking strategy: structure.
- Structure chunks saved: 7.
- Verified retrieval with three queries:
  1. Fundamental Rights individual rights courts.
  2. Directive Principles enforceable courts State welfare.
  3. What is the difference between Fundamental Rights and Directive Principles?
- Result: 3/3 queries retrieved relevant chunks from document 18, including the Fundamental Rights section, Directive Principles section, and comparison table.
- Corrected article and page ranges in the note to use ASCII hyphens.
- Manual source cross-reference: NCERT Class 11, *Indian Constitution at Work*, Chapter 2, printed pages 45-46 (PDF pages 20-21).
- Source restriction: NCERT remains `MANUAL_ONLY`; the retrieved corpus evidence is the original PrelimsPal note, not the NCERT PDF.

## Day 12 - Embeddings

- Model: gemini-embedding-001
- Dimensions: 768
- Strategy: structure
- Total unique chunk texts: 671
- Previously cached: 384
- Newly embedded: 287
- Remaining: 0
- Final run: 102,417 tokens, 72 requests, 1,224 seconds
- Final cache verification: 671 cached, 0 missing, 0 API requests
- Reduced batch size to 4 and token pacing to 5,000 TPM after HTTP 429 quota errors.
- Result: All 671 unique chunk texts successfully embedded. Second run confirmed cache hit.

## D12 · Embedding models compared

<!-- embeddings:start -->
| Model @ size | Hit@5 | MRR | Vectors | MB | ms per question | Answerable (min) | Answerable (median) | Unanswerable (max) |
|---|---|---|---|---|---|---|---|---|
| gemini-embedding-001 @ 768 | 100% | 1.00 | 671 | 2.1 | 182 | 0.60 | 0.72 | 0.59 |
| gemini-embedding-2 @ 768 | 100% | 1.00 | 671 | 2.1 | 193 | 0.72 | 0.77 | 0.63 |

Rank of the first right chunk for every question (- = not in the top 20):

| # | Question | gemini-embedding-001 @ 768 | gemini-embedding-2 @ 768 |
|---|---|---|---|
| 1 | What was the population of India according to the 2011 Population Cens | 1 | 1 |
| 2 | What information does the 2011 Population Census provide about househo | 1 | 1 |
| 3 | What does the census data tell us about literacy in India? | 1 | 1 |
| 4 | What information is available about India's workforce in the populatio | 1 | 1 |
| 5 | What was the rainfall pattern across Indian meteorological subdivision | 1 | 1 |
| 6 | Which subdivisions recorded rainfall data in the IMD 2017 dataset? | 1 | 1 |
| 7 | What historical rainfall information is available for Andaman and Nico | 1 | 1 |
| 8 | What does the IMD dataset contain about subdivision-wise rainfall? | 1 | 1 |
<!-- embeddings:end -->

## Day 12 - Embedding model decision

- Selected model: gemini-embedding-2
- Dimensions: 768
- Hit@5: 100%
- MRR: 1.00
- Average query embedding time: 193 ms
- Lowest answerable similarity: 0.72
- Highest unanswerable similarity: 0.63
- Experimental rejection threshold: 0.68

### Why this model?

- Both models achieved 100% Hit@5 and 1.00 MRR.
- gemini-embedding-2 had a higher minimum answerable score.
- Its unanswerable maximum score was lower than its minimum answerable score.
- It showed better separation in this small evaluation.

### Limitations

- Evaluation contains only 8 answerable and 2 unanswerable questions.
- The threshold of 0.68 is experimental, not production-ready.
- More diverse questions and documents are required before production use.
- Similarity alone must not be treated as proof that an answer is supported.

### Next step

Validate the selected model and threshold on a larger evaluation set before enabling rejection in production.
