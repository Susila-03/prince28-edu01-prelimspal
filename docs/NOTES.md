@'
# PrelimsPal — Development Notes

### D10 · Queue and worker
- Local manifest batch requested: 10 records.
- Eligible and processed in that run: 2 documents.
- Result: done 2, skipped 0, failed 0; 2 pages in 20 seconds.
- Other manifest records were already known to the database.
- Worker concurrency: 2. Ingest pace: 12 RPM.

### Kill test — verified 2026-11-29
- Synthetic test records queued: 20.
- At worker kill: queued 18, running 2, done 0, failed 0.
- Worker was force-killed using Docker Compose.
- Worker restarted successfully.
- Recovery result: done 20, skipped 0, failed 0.
- Final status: finished; 20 pages; 240.1 seconds.
- Recovery source: PostgreSQL unfinished-item records.
- No failed or dead-letter items in this recovery job.

### Dead-letter test
- Local report contains 1 dead-letter item.
- Test file: data/deadletter_test/missing.csv.
- Failure reason: downloaded-by-hand file unavailable in the worker environment.
- This is a separate test from the 20-document crash-recovery test.

### Docker Compose
- Services verified: db, migrate, redis, api, worker.
- API readiness: ready; database healthy.
- Worker can access the synthetic crash-test manifest.
- Temporary MANIFEST_FILE override was removed after testing.
- API and worker containers were recreated with normal configuration.

### Production deployment
- Render deployment: live, commit df9577a.
- /ready: database healthy.
- Embedded worker started and connected to Redis.
- Production ingestion endpoint accepted a 5-item job.
- The 5 manual-only files failed because they exist only on the laptop.
- Production dead-letter endpoint returned those 5 items.
- Unauthorized ingestion request returned HTTP 401.

### One thing that went wrong today, and how I fixed it
- Worker was force-killed while two jobs were running.
- Restarting the worker recovered unfinished work from PostgreSQL.
- All 20 synthetic documents eventually completed successfully.

### Security reminder
- A Groq API key was accidentally exposed in terminal output.
- Revoke that key and replace it in the local environment.
- Never commit or share API keys.
'@ | Set-Content .\docs\NOTES.md -Encoding utf8
