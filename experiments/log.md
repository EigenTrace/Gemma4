# Experiment log

One row per TEST run or submission. Dev score is out of the tasks in `data/dev_set.txt`. Build is the first 8 characters of the zip's sha256 from `dist/BUILD_INFO.txt`, so every number can be traced to an exact agent.

| Date | Build | Git | Change | Dev resolved | Avg min/task | Public LB | Notes |
|---|---|---|---|---|---|---|---|
| 2026-10-11 | (none) | (none) | Official sample minus adapters; budget 4 min / 40 calls / 60 turns / 180 s | not run | | Kaggle Error | System error on Kaggle's side; resubmit. Built in the notebook, before this repo existed. |
| 2026-10-11 | 55025cdb | 4b5cc17 | Same agent, first TEST run: 3-task smoke test | 0/3 | 4.1 | | All 3 hit the 4-min limit. requests: `pip install` hung 172 s (offline); rich: one 110 s think, then 3 malformed `read_file` calls; fastapi: patch submitted, but hidden tests need `inline_snapshot`, which the Kaggle sandbox lacks. vLLM startup 433 s. |
| 2026-10-13 | 55025cdb | 4b5cc17 | Same agent, first submission through the SUBMIT notebook (v1) | | | 0.10 | Submission ref 57155333, scored Oct 14. 0.10 = 6 of the 58 public tasks. Leaderboard that day: top 0.24 (14/58), many at 0.22 (13/58). |

## Failure buckets

Tally per run, from the transcripts of failed tasks.

| Build | Malformed tool call | Never found the right code | Wrong fix | Out of time | Lost track after compaction | Broke other tests | Can't pass in TEST env |
|---|---|---|---|---|---|---|---|
| 55025cdb (3 tasks) | 0 | 0 | 0 | 2 | 0 | 0 | 1 |
