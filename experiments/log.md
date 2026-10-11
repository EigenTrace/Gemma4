# Experiment log

One row per TEST run or submission. Dev score is out of the tasks in `data/dev_set.txt`. Build is the first 8 characters of the zip's sha256 from `dist/BUILD_INFO.txt`, so every number can be traced to an exact agent.

| Date | Build | Git | Change | Dev resolved | Avg min/task | Public LB | Notes |
|---|---|---|---|---|---|---|---|
| 2026-10-11 | (none) | (none) | Official sample minus adapters; budget 4 min / 40 calls / 60 turns / 180 s | not run | | Kaggle Error | System error on Kaggle's side; resubmit. Built in the notebook, before this repo existed. |

## Failure buckets

Tally per run, from the transcripts of failed tasks.

| Build | Malformed tool call | Never found the right code | Wrong fix | Out of time | Lost track after compaction | Broke other tests |
|---|---|---|---|---|---|---|
