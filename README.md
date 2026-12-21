# Gemma 4 Coding Agent

My entry for Kaggle's [Gemma 4 Developer Agent Competition](https://www.kaggle.com/competitions/gemma-4-developer-agent) (fall 2026): a bug-fixing agent built on Gemma 4, and the tooling to build, test and analyse it.

The task is in the style of SWE-bench. The agent gets a GitHub issue and a snapshot of the repository, works in an offline sandbox with a fixed set of tools, and has to produce a patch. A task counts as resolved only if hidden tests pass, with no partial credit.

The model is fixed: Gemma 4 31B with 4-bit weights and a 32,768-token context, running on four L4 GPUs. A submission is configuration, not code: a system prompt, a tool list, sampling settings and budgets. So the work is agent engineering. What is the model told, how long may it think, and how do you know whether a change helped?

## What's in here

| Part | Where | What it does |
|---|---|---|
| The agent | `submission/` | Agent config in Google ADK's YAML format, the system prompt, sampling settings and per-task budgets. Started from the official sample agent; each later change is recorded in the log. |
| Reproducible build | `scripts/pack.py` | Checks the agent against the harness rules before anything is uploaded, then builds a byte-identical zip for identical content. The zip's hash and the git commit go into `BUILD_INFO.txt`, so every score in the log points to one exact agent. |
| Test runs from the command line | `scripts/kernel.py`, `scripts/push_kaggle.sh`, `notebooks/` | The Kaggle notebooks are generated from Python files in this repo. One command starts a GPU run of the official harness on the dev set, another downloads the results. |
| Fixed dev set | `scripts/pick_dev_set.py` | Picks 20 of the 129 published tasks, in proportion to each repository's share, so every run is scored on the same tasks. |
| Transcript viewer | `scripts/show_trace.py` | Turns a raw trace into a step-by-step transcript with timings, token counts and tool errors. |
| Experiment log | `experiments/log.md` | One row per run: what changed and what it scored. Failures are tallied by bucket, and the first full run lists a one-line reason for every failed task. |
| Toy agent from scratch | `learn/` | A tool-calling loop written by hand, then a minimal coding agent with a Docker sandbox and hidden-test grading. Written to understand what the harness does. |

## The loop

```mermaid
flowchart LR
    A["Edit submission/"] --> B["pack.py<br/>validate, zip, build ID"]
    B --> C["Kaggle dataset<br/>new version"]
    C --> D["TEST notebook<br/>GPU, official harness, dev set"]
    D --> E["Traces, patches,<br/>hidden-test output"]
    E --> F["show_trace.py<br/>read the failed tasks"]
    F --> G["experiments/log.md<br/>score and failure buckets"]
    G --> A
```

Competition notebooks run with the internet off, so they can't clone a repository. A private Kaggle dataset carries each build to the notebook instead, and the results come back to the laptop for analysis.

```bash
# edit submission/, then:
git commit -am "what changed"
uv run scripts/pack.py                       # validate + zip
scripts/push_kaggle.sh "what changed"        # new dataset version
uv run scripts/kernel.py push test           # GPU run on the dev set (add --limit 3 for a smoke test)
uv run scripts/kernel.py fetch test --wait   # results → results/test-<time>/
uv run scripts/show_trace.py results/test-<time>
```

One-time setup, the submit commands and the costs are in [docs/workflow.md](docs/workflow.md).

### What `pack.py` checks

A rejected or crashed submission wastes the one submission allowed per day, so the build stops when it finds a mistake such as:

- A file type the harness doesn't accept, a symlink, more than one root config, or a submission over the size limit.
- A model name that isn't allowed, or agents that use different models.
- An `!include`, helper-agent or skill path that doesn't resolve inside the submission.
- A `{word}` in a prompt that ADK would read as a session-state variable and crash on at runtime.
- A sampling setting the harness forbids, or a token limit out of range.
- A missing budget file. The harness default is 60 minutes per task, which would break the 12-hour limit for the whole run.

It also prints the worst case for the whole run. The current agent sits right at the limit: about 120 tasks × (5 min + about 1 min of setup) = 12.0 hours.

## Results

My final standing is rank 2,776 of 7,139 on the private leaderboard with a score of 0.15, and rank 955 on the public one with 0.20 ([leaderboard](https://www.kaggle.com/competitions/gemma-4-developer-agent/leaderboard), read on Dec 21, 2026).

**Both of those scores come from a public agent, not from the one in this repository.** My two final picks were [Budget-Fit Single Agent](https://www.kaggle.com/code/verracodeguacas/gemma-4-agent-budget-fit-single-agent) (version 5) by Wilmer E. Henao, once unchanged and once with three tools removed. The best agent built in this project, v8, scored 0.15 public and 0.17 private. That was my highest private score, but I didn't select it.

All scored submissions:

| Date (2026) | Build | Agent | Public | Private |
|---|---|---|---|---|
| Oct 13 | `55025cdb` | Official sample agent without its placeholder adapters, 4 min per task | 0.10 | 0.12 |
| Nov 22 | `6ab77e6c` | Lower output cap, stop-after-submit rules, 5 min per task | 0.15 | 0.13 |
| Nov 25 | `dbdccd05` | v6: 8 min per task, thinking budget 2,048, more prompt rules | 0.13 | 0.13 |
| Nov 26 | `17c6b12d` | v8: v6 plus a fallback for malformed edits and an "extend, don't replace" rule | 0.15 | **0.17** |
| Nov 28 | `eb3d5ebf` | Budget-Fit Single Agent, unchanged (final pick) | 0.15 | 0.15 |
| Nov 29 | `a34cfc19` | Budget-Fit Single Agent minus three code-graph tools | 0.15 | 0.13 |
| Dec 1 | `a34cfc19` | The same files, second run (final pick) | 0.20 | 0.13 |

The last two rows are identical files, and they scored 0.15 and 0.20 on the public leaderboard. Each half of the test set has only about 60 tasks, so differences of a few hundredths are mostly noise.

`submission/` currently holds v3, which was tested on the dev set but never submitted. The later builds are not in this repository.

### Dev-set runs

| Build | What changed | Dev set | Public leaderboard |
|---|---|---|---|
| `55025cdb` | Official sample agent without its placeholder adapters, 4 min per task | 0 of 3 (smoke test) | 0.10 (6 of 58 tasks) |
| `b3edbc69` | Output cap 16,384 → 8,192 tokens, stop after a non-empty submit, 6 min per task | 3 of 20 | |
| `106356f4` | Thinking budget 4,096 → 1,024 tokens, 5 min per task | 3 of 20 | |

Both full dev runs undercount. In each, two failed tasks had a fix that matched the reference patch and failed only because the Kaggle notebook sandbox differs from the real grader, so the true figure is about 5 of 20.

The run history up to Nov 23, including the smoke tests, is in [experiments/log.md](experiments/log.md).

## What the transcripts showed

Most changes to the agent came from reading the traces of failed tasks. The findings below were measured in my own runs; the details are in [docs/harness-notes.md](docs/harness-notes.md) and the log.

1. **Running out of time was the largest failure bucket.** In the first full run, 6 of the 17 failed tasks ran out of time, most of them before any edit to the source. Single thinking steps of about 4,100 tokens took about 120 seconds of a 6-minute budget.
2. **A smaller thinking budget moved the time around but didn't save it.** Cutting `thinking_budget` from 4,096 to 1,024 shortened the longest reply from about 4,140 tokens to about 1,650, but total output only fell from 144k to 135k tokens, and the same 3 tasks were resolved. The model thought in more, shorter steps.
3. **Thinking stays in the context.** After a 3,971-token think, the next prompt grew from 5,074 to 9,089 tokens. Thinking costs decode time once and context space on every later step.
4. **The output cap competes with the prompt.** With `max_output_tokens` at 16,384 in a 32,768-token window, one task crashed with `ContextWindowExceededError` once its prompt passed 16,384 tokens. After the cap was halved, no task crashed in the next run.
5. **In these runs `submit_patch` didn't end the task, and each call replaced the last patch.** One task submitted 7 times, and a non-empty patch was overwritten by later empty ones. The prompt now says to stop after the first non-empty submit. That rule alone was not enough for this task: in the next run it submitted 20 times.
6. **Wrong fixes missed on names and API details.** Each of the 5 wrong fixes in the first full run got a name or an API detail wrong that the hidden tests check: for example `DeprecationWarning` where the repository has its own `FastAPIDeprecationWarning`, or an error message copied from the issue when the merged wording differed. The latest prompt tells the agent to grep for how the repository already does something before it invents a name.
7. **The test sandbox is not the grader.** The notebook sandbox lacks packages the hidden tests need (`inline_snapshot`, `dirty_equals`) and runs `requests` tests against an installed copy instead of the patched source. Those failures get their own bucket ("can't pass in TEST env"), so they are tracked apart from real agent failures.

## Repository layout

| Path | What it is | In git? |
|---|---|---|
| `submission/` | The agent itself. The only folder that gets zipped and submitted. | yes |
| `scripts/` | Build, upload, run and analysis scripts (see above), plus `fetch_data.sh` and `init_submission.py` for first-time setup. | yes |
| `notebooks/` | Source of the two Kaggle notebooks: TEST (GPU) and SUBMIT (CPU). | yes |
| `docs/` | [Agents 101](docs/agents-101.md), [harness notes](docs/harness-notes.md), [workflow](docs/workflow.md). | yes |
| `experiments/log.md` | Run history and failure analysis. | yes |
| `learn/` | The from-scratch toy agent. See [learn/README.md](learn/README.md). | yes |
| `data/` | Competition files. | no (competition data can't be redistributed) |
| `dist/`, `results/` | Build output and downloaded run results. | no |

## Running it yourself

You need a Kaggle account with access to the competition data, the [Kaggle CLI](https://github.com/Kaggle/kaggle-api) and [uv](https://docs.astral.sh/uv/). The scripts default to my Kaggle username; set `KUSER` to yours:

```bash
export KUSER=<your-kaggle-username>
scripts/fetch_data.sh               # the small competition files → data/
uv run scripts/pick_dev_set.py      # 20 tasks → data/dev_set.txt
uv run scripts/pack.py --check      # validate submission/ without building
```

`pack.py --check` needs no Kaggle account or competition data, so it is the quickest way to see the validator work.

## Built with

Python, Google ADK agent configs (YAML), the Kaggle CLI and notebooks, uv, Docker (for the toy sandbox) and the Gemini API (for the learning scripts).

## Credits

`submission/` started from the competition's official sample agent, and `notebooks/test_notebook.py` is adapted from the official Getting Started notebook. The competition's task files are not included in this repository. My two final picks were based on [Budget-Fit Single Agent](https://www.kaggle.com/code/verracodeguacas/gemma-4-agent-budget-fit-single-agent) by Wilmer E. Henao (Apache 2.0); its files are not in this repository.
