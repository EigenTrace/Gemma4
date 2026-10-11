# gemma4-agent

My entry for the Kaggle competition [Google – The Gemma 4 Developer Agent Competition](https://www.kaggle.com/competitions/gemma-4-developer-agent).

**Keep this repo private until the final deadline (Dec 2, 2026).** The rules forbid sharing code outside the team before then. After the deadline it can go public as a portfolio piece.

## What's in here

| Path | What it is | In git? |
|---|---|---|
| `submission/` | The agent itself: `agent.yaml`, prompts, sampling config, budgets, sub-agents, skills. This is the only folder that gets zipped and submitted. | yes |
| `scripts/` | Helpers for the loop: download data, start the agent, validate and zip it, push it to Kaggle, pick a dev set. | yes |
| `notebooks/` | The code that goes into the two Kaggle notebooks (TEST and SUBMIT). | yes |
| `docs/` | Notes: [agents 101](docs/agents-101.md), [harness facts](docs/harness-notes.md), [workflow](docs/workflow.md). | yes |
| `experiments/log.md` | One row per test run or submission: what changed and what it scored. | yes |
| `data/` | Official competition files, downloaded by `scripts/fetch_data.sh`. | no (competition data can't be redistributed) |
| `dist/` | Build output: `submission.zip`, `BUILD_INFO.txt`, Kaggle dataset metadata. | no |

## One-time setup (Mac)

1. Install the Kaggle CLI: `uv tool install kaggle`, then check `kaggle --version`.
2. Create an API token on kaggle.com (Settings → API) and save it where the CLI looks (see [workflow](docs/workflow.md#one-time-setup)).
3. Download the official files: `scripts/fetch_data.sh`
4. Start the agent from the official sample: `uv run scripts/init_submission.py`
5. Pick the dev set: `uv run scripts/pick_dev_set.py`
6. Build and push the first version: `uv run scripts/pack.py && scripts/push_kaggle.sh "baseline"`
7. Set up the TEST and SUBMIT notebooks on Kaggle (see [workflow](docs/workflow.md#kaggle-notebooks)).

## The loop

| Step | Where | Command or action |
|---|---|---|
| 1. Change the agent | Mac | Edit files in `submission/` (usually `prompts/system.md`, `eval_config.yaml` or `configs/sampling.yaml`). |
| 2. Validate and zip | Mac | `uv run scripts/pack.py` |
| 3. Upload | Mac | `scripts/push_kaggle.sh "what changed"` |
| 4. Test | Kaggle TEST notebook (L4×4) | Update the dataset input to the latest version, run the dev set, read the failures. |
| 5. Record | Mac | Add a row to `experiments/log.md`, commit. |
| 6. Submit (only when the dev score improves) | Kaggle SUBMIT notebook (CPU) | Update the dataset input, Save Version, Submit. One submission per day. |
