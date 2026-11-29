
# PrelimsPal — Development Notes

### D10 · Queue and worker
- First run: 3 data documents queued, finished in ___ s. Done ___, skipped ___, failed ___
- Pace: ___ s per document (INGEST_RPM = 12.0, INGEST_CONCURRENCY = 2)

### Kill test
- Queued: 20. At the kill: queued 18, running 2, done 0, failed 0
- After the new worker: done 20 + skipped 0 + failed 0 = 20
- Documents in the database: 20, different ids: 20
- The interrupted items came back after an exact elapsed time not recorded. Both were retried (attempts=2).
- Why nothing was doubled: the database uses unique document identifiers to prevent duplicate records.

### Dead-letter list
| Stage (parse / extract / download / gave up) | Items | What I did |
|---|---:|---|
| Download | 1 | Created the missing test CSV and retried; the retry succeeded in 7 seconds |

### Live ingestion
- PrelimsPal on Render: Not independently verified in this session.
- A request without the token gets status 403.

### Week 2 against Monday's estimate
- docs/CAPACITY.md said: 754 pages, 154,492 tokens. docs/INGEST_REPORT.md says: 190 pages, 173,857 tokens
- The difference, and why: fewer pages but more extracted text per page in the current corpus.

### One thing that went wrong today, and how I fixed it
- The report script printed statistics but did not create a Markdown file. I updated it to generate docs/INGEST_REPORT.md.
