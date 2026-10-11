# gemma4-agent

My entry for the Kaggle competition [Google – The Gemma 4 Developer Agent Competition](https://www.kaggle.com/competitions/gemma-4-developer-agent).

**Keep this repo private until the final deadline (Dec 2, 2026).** The rules forbid sharing code outside the team before then. After the deadline it can go public as a portfolio piece.

## What's in here

| Path | What it is | In git? |
|---|---|---|
| `submission/` | The agent itself: `agent.yaml`, prompts, sampling config, budgets, helper agents, skills. The only folder that gets zipped and submitted. | yes |
| `scripts/fetch_data.sh` | Download the small competition files into `data/`. | yes |
| `scripts/init_submission.py` | Create `submission/` from the official sample. | yes |
| `scripts/pick_dev_set.py` | Choose the fixed dev set of tasks. | yes |
| `scripts/pack.py` | Validate the agent against the harness rules and build `dist/submission.zip`. | yes |
| `scripts/push_kaggle.sh` | Upload the build as a new version of the private dataset. | yes |
| `scripts/kernel.py` | Start the TEST or SUBMIT notebook on Kaggle and download its output. | yes |
| `scripts/show_trace.py` | Readable transcript of a task from a TEST run, for failure analysis. | yes |
| `notebooks/` | Source of the two Kaggle notebooks. | yes |
| `docs/` | [Agents 101](docs/agents-101.md), [harness notes](docs/harness-notes.md), [workflow](docs/workflow.md). | yes |
| `experiments/log.md` | One row per run: what changed and what it scored. | yes |
| `data/` | Competition files and reference notebooks. | no (competition data can't be redistributed) |
| `dist/`, `results/` | Build output and downloaded run results. | no |

## The loop

```bash
# edit submission/, then:
uv run scripts/pack.py                       # validate + zip
git commit -am "what changed"
scripts/push_kaggle.sh "what changed"        # new dataset version
uv run scripts/kernel.py push test           # GPU run on the dev set (add --limit 3 for a smoke test)
uv run scripts/kernel.py fetch test --wait   # results → results/test-<time>/
```

Read the failed tasks' logs, add a row to `experiments/log.md`, and submit only when the dev score clearly improves. Details, one-time setup and the submit commands are in [docs/workflow.md](docs/workflow.md).
