# Ingestion report

<!-- generated:start -->

## Generated: 2026-11-30 04:55 UTC

### Documents

| Document type | Count |
|---|---:|
| data | 45 |
| record | 20 |

### Pages and text size

- Total pages: **232**
- Characters of extracted text: **703,986**
- Estimated tokens (characters / 4): **175,996**

### Ingestion status

| Status | Files |
|---|---:|
| done | 45 |

### Parse failures

None.

### Dead-letter items

Total failed items: **0**

No failed ingestion items in this database.

### Worker crash-recovery test

- Job ID: `00cc15e8d3bc4cbca5a83aef947b0dd6`
- Requested: **20**
- Database items: **20**
- Done: **20**
- Skipped: **0**
- Failed: **0**
- Queued: **0**
- Running: **0**
- Pages processed: **20**
- Measured API elapsed time: **304.7 seconds (5.1 minutes)**
- Worker was force-killed during processing and restarted.
- Final API result: finished, with zero dead-letter items.
<!-- generated:end -->

## What I learnt

- PostgreSQL keeps ingestion job and item status, so recovery can continue after the Redis worker is interrupted.
- Restarting the worker successfully completed the remaining queued and interrupted items without losing the job.
- LLM rate limits can delay processing, so retry handling is important for reliable ingestion.
