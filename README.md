# Gemma 4 Coding Agent

My entry for Kaggle's [Gemma 4 Developer Agent Competition](https://www.kaggle.com/competitions/gemma-4-developer-agent) (fall 2026): a bug-fixing agent built on Gemma 4, and the tooling to build, test and analyse it.

The task is in the style of SWE-bench. The agent gets a GitHub issue and a snapshot of the repository, works in an offline sandbox with a fixed set of tools, and has to produce a patch. A task counts as resolved only if hidden tests pass, with no partial credit.

The model is fixed: Gemma 4 31B with 4-bit weights and a 32,768-token context, running on four L4 GPUs. A submission is configuration, not code: a system prompt, a tool list, sampling settings and budgets. So the work is agent engineering. What is the model told, how long may it think, and how do you know whether a change helped?

## How Claude was used

I built this with Claude, Anthropic's AI model. Up to v3, Claude helped me with the scripts, the notebooks, the docs, the baseline agent, v2, v3 and the labels for the failed tasks. Its co-author line is on 20 of the 28 commits from that time; v2, v3 and the labels are among those without it. From Nov 24, 2026, Claude ran the improve, test and submit loop on its own: it wrote v4 to v10, ran the GPU tests and made the submissions. I approved submitting v6, v8 and the unchanged Budget-Fit agent, and left the last two submissions and the final picks to Claude. Claude also wrote this README.

## What's in here

| Part | Where | What it does |
|---|---|---|
| The agent | `submission/` | Agent config in Google ADK's YAML format, the system prompt, sampling settings and per-task budgets. Started from the official sample agent; each later change is recorded in the log. This is v8, the last of this project's own builds to be submitted. |
| Reproducible build | `scripts/pack.py` | Checks the agent against the harness rules before anything is uploaded, then builds a byte-identical zip for identical content. The zip's hash and the git commit go into `BUILD_INFO.txt`, so every score in the log points to one exact agent. |
| Test runs from the command line | `scripts/kernel.py`, `scripts/push_kaggle.sh`, `notebooks/` | The Kaggle notebooks are generated from Python files in this repo. One command starts a GPU run of the official harness on the dev set, another downloads the results. |
| Fixed dev set | `scripts/pick_dev_set.py` | Picks 20 of the 129 published tasks, in proportion to each repository's share, so that builds can be compared on the same tasks. |
| Transcript viewer | `scripts/show_trace.py` | Turns a raw trace into a step-by-step transcript with timings, token counts and tool errors. |
| Run comparison | `scripts/compare_runs.py`, `scripts/failure_modes.py` | The first compares test runs task by task (solved or not, minutes, tool calls, output tokens), with totals per run and a sign test on the tasks that changed. The second sorts every failed task by how it failed, using the reference patches. |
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
SLUG=gemma4-agent-dev scripts/push_kaggle.sh "what changed"   # new version of the dataset that test runs read
uv run scripts/kernel.py push test           # GPU run on the dev set (add --limit 3 for a smoke test)
uv run scripts/kernel.py fetch test --wait   # results → results/test-<time>/
uv run scripts/show_trace.py results/test-<time>
uv run scripts/compare_runs.py results/test-<old> results/test-<new>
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

It also prints the worst case for the whole run and warns when that is over the limit. For v8 it does: about 120 tasks × (8 min + about 1 min of setup) = 18 hours. A run fits into 12 hours only because most tasks end early. In test runs of 12 and 20 tasks, builds with this budget averaged 4.2 to 5.1 minutes per task, and v6 and v8 both finished in time when Kaggle scored them.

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

`submission/` holds v8, the exact files of build `17c6b12d`. v10, built after it, did no better on the test tasks and was never submitted. Its files are not in this repository.

### Dev-set runs

These test runs used Kaggle GPUs and tasks from the 129 published ones.

- **Sandbox.** "Plain" is the standard notebook sandbox, which fails some correct fixes (finding 7 below). "Scorer-like" is a sandbox closer to the real grader, used from the second v5 run on (Nov 24). Scores from the two can't be compared.
- **Tasks.** The dev set is the 20 tasks the builds were tuned on. The holdout is 20 other tasks, first used for v7.

| Build | What changed | Sandbox | Tasks | Resolved | Public leaderboard |
|---|---|---|---|---|---|
| `55025cdb` | Official sample agent without its placeholder adapters, 4 min per task | plain | 3 dev tasks (smoke test) | 0 of 3 | 0.10 (6 of 58 tasks) |
| `b3edbc69` | Output cap 16,384 → 8,192 tokens, stop after a non-empty submit, 6 min per task | plain | dev set | 3 of 20 | |
| `106356f4` (v2) | Thinking budget 4,096 → 1,024 tokens, 5 min per task | plain | dev set | 3 of 20 | |
| `b848c137` (v3) | Read 150–200 lines at once and don't re-read, reuse the repository's conventions, put check scripts in a file | plain | 12 dev tasks | 3 of 12 | |
| `21e5a5e5` (v4) | Check the budget every 8 calls, first edit by call 15, don't repeat a call that failed twice; unused tools and the helper agent removed | plain | dev set | 3 of 20 | |
| `1e407347` (v5) | 8 min per task, thinking budget 2,048, budget facts and the task statement in the prompt | plain | dev set | 4 of 20 | |
| `1e407347` (v5) | Same files | scorer-like | dev set | 6 of 20 | |
| `dbdccd05` (v6) | No `"""` in tool arguments, old tests may assert the old behaviour, wire new features in everywhere | scorer-like | dev set | 7 of 20 | 0.13 (8 of 58 tasks) |
| `740a5afa` (v7) | Fallback for garbled `edit_file` calls, read big files in ranges | scorer-like | dev set | 7 of 20 | |
| `740a5afa` (v7) | Same files | scorer-like | holdout | 10 of 20 | |
| `17c6b12d` (v8) | One more rule: extend existing behaviour rather than replace it | scorer-like | 12 selected tasks (see below) | 7 of 12 (v7: 6 of 12) | 0.15 (9 of 58 tasks) |
| `1d8cebeb` (v10) | Write less (don't quote code, short check scripts), thinking budget 1,024, 20 s limit on check scripts | scorer-like | dev set | 6 of 20 | |
| `1d8cebeb` (v10) | Same files | scorer-like | holdout | 9 of 20 | |

**Differences of one or two tasks are noise.** v6 and v7 both resolved 7 of 20, but not the same 7. These runs don't show that any of v6, v7, v8 and v10 is better than the others.

- The plain-sandbox scores are too low. In the `b3edbc69` and v2 runs, two failed tasks had a fix that matched the reference patch and failed only because of the sandbox, so the true figure for both is about 5 of 20. The same two tasks are what v5 gained in the scorer-like sandbox.
- v7 did better on the holdout than on the dev set, so there is no sign that its rules only fit the tasks they were tuned on. That run is also the only clean holdout score in this table: the v8 rule was written for a task that v7 had failed there, and v10 includes that rule.
- v8 was tested on 12 tasks only: 6 that v7 had failed on the holdout and 6 that v7 had passed. It solved the task its rule was written for and kept the 6 passes. It never had a full run on the dev set or the holdout.
- Over the 40 dev and holdout tasks together, v7 resolved 17 and v10 resolved 15.

The full run history from Oct 11 to Dec 3, including the smoke tests, is in [experiments/log.md](experiments/log.md).

## What the transcripts showed

Some changes to the agent came from reading the traces of failed tasks, others from public notebooks and forum posts (most of v5 and v6). The findings below were measured in my own runs unless a source is named; the details are in [docs/harness-notes.md](docs/harness-notes.md) and the log.

1. **Running out of time was the largest failure bucket.** In the first full run, 6 of the 17 failed tasks ran out of time, most of them before any edit to the source. Single thinking steps of about 4,100 tokens took about 120 seconds of a 6-minute budget.
2. **A smaller thinking budget moved the time around but didn't save it.** Cutting `thinking_budget` from 4,096 to 1,024 shortened the longest reply from about 4,140 tokens to about 1,650, but total output only fell from 144k to 135k tokens, and the same 3 tasks were resolved. The model thought in more, shorter steps.
3. **Thinking stays in the context.** After a 3,971-token think, the next prompt grew from 5,074 to 9,089 tokens. Thinking costs decode time once and context space on every later step.
4. **The output cap competes with the prompt.** With `max_output_tokens` at 16,384 in a 32,768-token window, one task crashed with `ContextWindowExceededError` once its prompt passed 16,384 tokens. After the cap was halved, no task crashed in the next run.
5. **In these runs `submit_patch` didn't end the task, and each call replaced the last patch.** One task submitted 7 times, and a non-empty patch was overwritten by later empty ones. The prompt now says to stop after the first non-empty submit. That rule alone was not enough for this task: in the next run it submitted 20 times.
6. **Wrong fixes missed on names and API details.** Each of the 5 wrong fixes in the first full run got a name or an API detail wrong that the hidden tests check: for example `DeprecationWarning` where the repository has its own `FastAPIDeprecationWarning`, or an error message copied from the issue when the merged wording differed. The latest prompt tells the agent to grep for how the repository already does something before it invents a name.
7. **The plain test sandbox is not the grader, and a closer one fixed most of that.** The standard notebook sandbox lacks packages the hidden tests need (`inline_snapshot`, `dirty_equals`) and runs `requests` tests against an installed copy instead of the patched source. Those failures got their own bucket ("can't pass in TEST env"), so they were tracked apart from real agent failures. Since Nov 24 the test notebook uses a scorer-like sandbox ported from a public notebook by Zbigniew Kirchner, who measured that 127 of the 129 reference patches pass there, against 52 in a plain notebook. `rich_3296` and `requests_7315`, whose correct fixes the plain sandbox had failed, passed in the first run.

## Repository layout

| Path | What it is | In git? |
|---|---|---|
| `submission/` | The agent itself. The only folder that gets zipped and submitted. | yes |
| `scripts/` | Build, upload, run and analysis scripts (see above), plus `fetch_data.sh` and `init_submission.py` for first-time setup. | yes |
| `notebooks/` | Source of the two Kaggle notebooks: TEST (GPU) and SUBMIT (CPU). | yes |
| `docs/` | [Agents 101](docs/agents-101.md), [harness notes](docs/harness-notes.md), [workflow](docs/workflow.md). | yes |
| `experiments/log.md` | Run history and failure analysis. | yes |
| `learn/` | The from-scratch toy agent. See [learn/README.md](learn/README.md). | yes |
| `LICENSES/` | The Apache 2.0 licence text for the parts named in the [credits](#credits). | yes |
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

`submission/` started from the competition's official sample agent, and `notebooks/test_notebook.py` is adapted from the official Getting Started notebook (Apache 2.0). Its scorer-like sandbox (cell 3b) is ported from [Gemma 4 Agent: Run Your Agent Locally](https://www.kaggle.com/code/zbigniewkirchner/gemma-4-agent-run-your-agent-locally) by Zbigniew Kirchner (Apache 2.0) and uses the Local Eval datasets published with it. The competition's task files are not included in this repository. My two final picks were based on [Budget-Fit Single Agent](https://www.kaggle.com/code/verracodeguacas/gemma-4-agent-budget-fit-single-agent) by Wilmer E. Henao (Apache 2.0); its files are not in this repository. Three parts of the v8 prompt come from another public notebook, [LB 0.22 | 3 tweaks, 40 tool calls, no training](https://www.kaggle.com/code/bliverrigpdoge/lb-0-22-3-tweaks-40-tool-calls-no-training) (Apache 2.0), which builds on Budget-Fit: the sentence on what happens when the budget runs out (also in Budget-Fit), the rule for a used-up call budget, and the task statement repeated at the end.

The Apache 2.0 licence text is in [LICENSES/Apache-2.0.txt](LICENSES/Apache-2.0.txt). It covers the parts taken from the Apache 2.0 notebooks above: the official notebook's code in `notebooks/test_notebook.py` and the sandbox in cell 3b, both modified here, and the three parts of the v8 prompt. It does not cover the rest of this repository.
