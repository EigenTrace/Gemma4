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
| 2026-11-23 | 106356f4 | f072daa | v2: `thinking_budget` 4096 to 1024, on top of 6ab77e6c (5 min/task) | 3/20 | 4.05 | | Same 3 resolved (fastapi_14463, rich_3067, rich_3882), no regressions. Longest reply about 1,650 tokens (was 4,143), but total output tokens barely moved (135k vs 144k): the model now thinks in more, shorter steps. 5 of the 6 out-of-time tasks still made no edit; 10 tasks hit the 5-min limit. Re-reads unchanged (139 of 193 `read_file` calls). requests_7315 and rich_3296 again had gold-equivalent fixes failed only by the sandbox, so about 5/20 under the real grader, same as b3edbc69. vLLM startup 360 s. A duplicate run (kernel version 6) was cancelled after 16 min. GPU quota after the run: 3.5 h of this week's 6 h used (resets Nov 28 00:00 UTC). |

**Final standing** (Kaggle leaderboard, read on 2026-12-21): private 0.15, rank 2,776 of 7,139; public 0.20, rank 955. Both scores come from the public Budget-Fit Single Agent (verracodeguacas on Kaggle): 0.15 private from its unchanged files, 0.20 public from a version with three tools removed. The rows above stop on Nov 23. Later scores (public / private): 6ab77e6c, pending above, 0.15 / 0.13; v6 0.13 / 0.13; v8 0.15 / 0.17, the best private score, not selected. The full table is in the README.

## Failure buckets

Tally per run, from the transcripts of failed tasks.

| Build | Malformed tool call | Never found the right code | Wrong fix | Out of time | Lost track after compaction | Broke other tests | Can't pass in TEST env | Crashed |
|---|---|---|---|---|---|---|---|---|
| 55025cdb (3 tasks) | 0 | 0 | 0 | 2 | 0 | 0 | 1 | 0 |
| a83f0aee (3 tasks) | 0 | 1 | 0 | 0 | 0 | 0 | 1 | 1 |
| b3edbc69 (20 tasks, 17 failed) | 0 | 2 | 5 | 6 | 0 | 1 | 3 | 0 |

### b3edbc69 failures, one label each (classified Nov 23)

Rule: each task gets the first thing that would fail in the real grader. A fix that matches the gold patch but fails only because of the Kaggle sandbox is "Can't pass in TEST env".

| Task | Label | Why |
|---|---|---|
| fastapi_14419 | Out of time | No edit. Four long thinks took about 320 of its 363 s. |
| fastapi_15745 | Out of time | Large refactor, no edit. Two malformed `read_file` calls and a 3,740-token think. |
| rich_3063 | Out of time | 6 of its 7 tool errors were shell quoting inside `python3 -c`. Never edited `rich/markup.py`; the patch was a scratch file. |
| rich_3471 | Out of time | One 4,125-token think took 120 s. Never found the bug. |
| rich_3506 | Out of time | Two maximum-length thinks (about 4,140 tokens, about 120 s each). No edit. |
| fastapi_15800 | Out of time | Gold patch is 657 lines. All 40 tool calls went on reading by 260 s, so the final edit was refused. |
| fastapi_14964 | Wrong fix | Used `DeprecationWarning`; the tests expect the repo's own `FastAPIDeprecationWarning`. Also blocked by missing `inline_snapshot`. |
| fastapi_15030 | Wrong fix | Added `SSEResponse`; the tests import `EventSourceResponse`. Gold patch is 534 lines in 9 files. Also blocked by `inline_snapshot`. |
| fastapi_13713 | Wrong fix | Named the parameter `external_docs`, as the issue says, but the tests use `openapi_external_docs`. It also put `externalDocs` inside `info`. Also blocked by missing `dirty_equals`. |
| fastapi_14479 | Wrong fix | Copied the message from the issue ("Query param ... must be of one of ..."); the tests expect the merged wording ("Query parameter ... must be one of ..."). |
| fastapi_14978 | Wrong fix | Added `strict_content_type` to `Body`; the tests pass it to `FastAPI`/`APIRouter` (TypeError). Also blocked by `inline_snapshot`. |
| requests_6757 | Never found the right code | The issue is about CI ("Test on urllib3 1.26.x"); the fix is in `compat.py`/`utils.py`. It edited only `tox.ini` (dropped), padded the patch with junk edits, and hit the 60-turn limit. |
| rich_3935 | Never found the right code | The fix is in `rich/table.py`, which it never opened. 29 calls went on `rich/console.py`; its `padding.py` edit was refused after 40 calls. |
| rich_4070 | Broke other tests | Moved imports (`getpass`, `escape`, `zlib`) out of module level without importing them where used: NameError in 6 console tests. |
| fastapi_14482 | Can't pass in TEST env | Missing `inline_snapshot`. Whether its partial fix was right is unknown. |
| rich_3296 | Can't pass in TEST env | Fix identical to gold; the new hidden test passed. The 4 failures are Pygments-dependent syntax tests. |
| requests_7315 | Can't pass in TEST env | Fix identical to gold. The tests import an installed `requests`, not `/workspace/src`, so the old code ran. |

Also seen, not counted as the main cause: malformed `read_file` calls, with arguments stuffed into `filepath` or a `start_line\"` key, in 4 tasks; the 40-call budget used up in 3 tasks, mostly by re-reading one file in small windows.
