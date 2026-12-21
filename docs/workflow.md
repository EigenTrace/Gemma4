# Workflow

## Why it is set up this way

The agent is a folder of YAML and Markdown, so it is written and versioned on the Mac. Running it needs Kaggle's GPUs, and competition notebooks run with internet off, so they can't `git clone` anything. Two things bridge the gap, both driven by the Kaggle CLI:

| Piece | Where | Role |
|---|---|---|
| This repo | Mac | Source of truth. Every change is a commit. |
| Dataset `while404/gemma4-agent` (private) | Kaggle | Carries each build: `submission.zip`, `BUILD_INFO.txt`, `dev_set.txt`. Read by the SUBMIT notebook, so it changes only when a build is submitted. Updated by `scripts/push_kaggle.sh`. |
| Dataset `while404/gemma4-agent-dev` (private) | Kaggle | The same files for the build under test. Read by the TEST notebook. Updated by `SLUG=gemma4-agent-dev scripts/push_kaggle.sh`. |
| Notebook `while404/gemma4-agent-test` (private, GPU) | Kaggle | Generated from `notebooks/test_notebook.py`. Runs the build on the dev set with the official harness. Started by `scripts/kernel.py push test`. |
| Notebook `while404/gemma4-agent-submit` (private, CPU) | Kaggle | Generated from `notebooks/submit_cell.py`. Copies `submission.zip` to its output; this is the notebook you submit. |

Results come back to the Mac with `scripts/kernel.py fetch test`, so failure analysis happens locally on real transcripts.

| Alternative | Why not |
|---|---|
| Copy & Edit notebooks in the Kaggle UI | Code lives outside git, and it's easy to test one thing and submit another. |
| Clone from GitHub inside the notebook | Needs internet, which competition notebooks don't have. |
| Run the model on the Mac | The 31B model needs 4 GPUs. |

## One-time setup

```bash
uv tool install kaggle                     # Kaggle CLI
# kaggle.com → Settings → API → Generate New Token, copy it, then:
mkdir -p ~/.kaggle && pbpaste > ~/.kaggle/access_token && chmod 600 ~/.kaggle/access_token
kaggle competitions files gemma-4-developer-agent   # check it works

scripts/fetch_data.sh                      # HARNESS_README.md, tasks.jsonl, sample agent → data/
uv run scripts/init_submission.py          # submission/ from the sample, minus placeholder adapters
uv run scripts/pick_dev_set.py             # 20 tasks, stratified by repo → data/dev_set.txt
```

The competition data is about 22 GB, almost all repo snapshots; `fetch_data.sh` downloads only the small files.

## The loop

| Step | Command | Notes |
|---|---|---|
| 1. Change one thing | edit `submission/` | One change per run, so you know what caused a difference. |
| 2. Commit | `git commit -am "what changed"` | First, so the build records a clean commit (otherwise `BUILD_INFO.txt` says `-dirty`). |
| 3. Validate and zip | `uv run scripts/pack.py` | Refuses to build anything the harness would reject; writes the commit into `BUILD_INFO.txt`. |
| 4. Upload | `SLUG=gemma4-agent-dev scripts/push_kaggle.sh "what changed"` | New version of the dataset that TEST runs read. |
| 5. Test on Kaggle | `uv run scripts/kernel.py push test` | Add `--limit 3` for a quick smoke test. Check progress with `uv run scripts/kernel.py status test`. Push once: every push starts another run, and an earlier run keeps going (at most 2 GPU runs at a time). |
| 6. Download results | `uv run scripts/kernel.py fetch test --wait` | Saves to `results/test-<time>/`. |
| 7. Analyse | `uv run scripts/compare_runs.py results/test-<old> results/test-<new>` | Task by task: resolved per run, gold-matching fixes, sandbox problems, reads, first edit, and a real-grader estimate. Then read the traces of the failed tasks (`scripts/show_trace.py`). |
| 8. Log | add a row to `experiments/log.md`, commit | |
| 9. Submit (only when the dev score clearly improves) | see below | One per day. |

### What a TEST run returns

| File | Contents |
|---|---|
| `BUILD_INFO.txt` | Which build ran. Must match your `dist/BUILD_INFO.txt`. |
| `run_summary.json` | Resolved count, average agent minutes, average wall minutes per task, vLLM startup time. |
| `run_tasks.jsonl` | One line per task: resolved, tool calls, duration, errors. |
| `results/traces/trace_<id>.json` | Full trace: thoughts, tool calls, token usage. |
| `results/patches/<id>.patch` | The diff the agent produced. |
| `results/test_outputs/<id>.log` | Hidden-test pytest output. |

`uv run scripts/show_trace.py results/test-<time>` gives a one-line summary per task; `uv run scripts/show_trace.py <trace file>` prints a step-by-step transcript with timings. (The `results/logs/` files are empty in TEST runs; the traces have everything.)

Sort each failure into one bucket (malformed tool call, never found the right code, wrong fix, out of time, lost track after compaction, broke other tests) and tally them in the log.

### Submitting

```bash
scripts/push_kaggle.sh "what changed"          # upload the build to the dataset SUBMIT reads
uv run scripts/kernel.py push submit           # CPU notebook; prints its version number, e.g. 3
uv run scripts/kernel.py fetch submit --wait   # check submission.zip and BUILD_INFO.txt in the output
kaggle competitions submit gemma-4-developer-agent -k while404/gemma4-agent-submit -v 3 -f submission.zip -m "build abcd1234"
kaggle competitions submissions gemma-4-developer-agent   # status and public score
```

After you submit, Kaggle reruns the SUBMIT notebook, unpacks its `submission.zip`, and runs the agent on the hidden tasks on its own 4× L4 machines. In October 2026 that meant a queue of about 33 hours before the run starts, up to 12 hours of running, then the score. Only one submission can be pending at a time.

The SUBMIT notebook has internet off and is pinned to the CPU image of a public notebook that scores with the same approach. The four quick `KERNEL_RUN_UNKNOWN_ERROR` failures on Oct 11 came from notebooks without those settings (the hand-made notebook had internet on).

Then tag the commit: `git tag sub-YYYY-MM-DD`.

## Costs and limits

- **GPU quota.** L4 notebooks use quota at 2× the normal rate. A 20-task run is roughly 15 minutes of vLLM startup plus about 5 minutes per task, so about 2 hours of runtime and 4 hours of quota. Check what's left with `kaggle quota` or on your Kaggle settings page.
- **Queues.** GPU runs can wait in a queue before starting; `kernel.py status` shows it.
- **Submissions.** The rules allow one per day, and only one can be pending. Errored submissions did not block further ones on Oct 11. Never submit a build that hasn't passed a TEST run.
- **Noise.** With 20 tasks, one task is 5 points. Treat differences of one or two tasks as noise; confirm big changes on a second run.
- **Privacy.** The repo, dataset and notebooks stayed private until the final deadline (Dec 2, 2026), as the competition rules require.
