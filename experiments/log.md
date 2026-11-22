# Experiment log

One row per TEST run or submission. Dev score is out of the tasks in `data/dev_set.txt`. Build is the first 8 characters of the zip's sha256 from `dist/BUILD_INFO.txt`, so every number can be traced to an exact agent.

| Date | Build | Git | Change | Dev resolved | Avg min/task | Public LB | Notes |
|---|---|---|---|---|---|---|---|
| 2026-10-11 | (none) | (none) | Official sample minus adapters; budget 4 min / 40 calls / 60 turns / 180 s | not run | | Kaggle Error | System error on Kaggle's side; resubmit. Built in the notebook, before this repo existed. |
| 2026-10-11 | 55025cdb | 4b5cc17 | Same agent, first TEST run: 3-task smoke test | 0/3 | 4.1 | | All 3 hit the 4-min limit. requests: `pip install` hung 172 s (offline); rich: one 110 s think, then 3 malformed `read_file` calls; fastapi: patch submitted, but hidden tests need `inline_snapshot`, which the Kaggle sandbox lacks. vLLM startup 433 s. |
| 2026-10-13 | 55025cdb | 4b5cc17 | Same agent, first submission through the SUBMIT notebook (v1) | | | 0.10 | Submission ref 57155333, scored Oct 14. 0.10 = 6 of the 58 public tasks. Leaderboard that day: top 0.24 (14/58), many at 0.22 (13/58). |
| 2026-10-26 | a83f0aee | 1acdc1d | Prompt: offline rule, combine commands, first edit by call 6, submit when <90 s left | 0/3 | 3.21 | | fastapi: submitted a code fix at 110 s after 13 calls (was 30), still blocked by missing `inline_snapshot`. requests: no `pip` hang, but edited only `tox.ini` (dropped from the patch), submitted 7 times, final patch empty, timed out. rich: crashed at ~215 s with ContextWindowExceededError (`max_output_tokens` 16384), patch is a scratch file only. vLLM startup 351 s. BUILD_INFO says f51ceb3-dirty (packed before commit); same build as 1acdc1d. |
| 2026-10-26 | b3edbc69 | 884afcd | `max_output_tokens` 16384 to 8192; prompt: stop after a non-empty submit, only source files count; time limit 4 to 6 min. First full dev-set run (Gate 2 baseline). | 3/20 | 4.4 | | Resolved: fastapi_14463, rich_3067, rich_3882. 9 of 20 hit the 6-min limit, 6 of them without submitting. requests_6757 submitted 20 times (patch size kept changing) and ended on the 60-turn limit with an empty patch. fastapi_15800 submitted an empty patch at 365 s, after the limit. Three changes at once, so the gain can't be credited to one of them. 6 min/task means about 11 h for 120 tasks if setup takes 1 min each: close to the 12 h limit. vLLM startup 347 s. |
| 2026-11-22 | 6ab77e6c | 84ad1c8 | Build b3edbc69's rules with the time limit cut from 6 to 5 min (12 h safety); submitted through the SUBMIT notebook (v2) | | | pending | Submission ref 58745984. Only change from the tested b3edbc69 is 6 to 5 min per task. pack.py worst case 12.0 h. |

## Failure buckets

Tally per run, from the transcripts of failed tasks.

| Build | Malformed tool call | Never found the right code | Wrong fix | Out of time | Lost track after compaction | Broke other tests | Can't pass in TEST env | Crashed |
|---|---|---|---|---|---|---|---|---|
| 55025cdb (3 tasks) | 0 | 0 | 0 | 2 | 0 | 0 | 1 | 0 |
| a83f0aee (3 tasks) | 0 | 1 | 0 | 0 | 0 | 0 | 1 | 1 |
