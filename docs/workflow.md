# Workflow

## Why it is set up this way

The agent is a folder of YAML and Markdown, so it can be written and versioned on the Mac. Running it needs Kaggle's GPUs, and Kaggle notebooks used for this competition run with internet off, so they can't `git clone` the repo. A private Kaggle **dataset** is the supported way to get files into a notebook, and the Kaggle CLI can upload a new version with one command.

| Option | Why not |
|---|---|
| Paste code into the notebook by hand | Error-prone, no history, easy to test one thing and submit another. |
| Clone from GitHub inside the notebook | Needs internet, which L4×4 notebooks and scoring reruns don't have. |
| Run the model on the Mac | The 31B model needs GPUs; the Mac has none suitable. |

So: git on the Mac is the source of truth, a private dataset carries each build to Kaggle, and two notebooks consume it.

| Piece | Where | Role |
|---|---|---|
| This repo | Mac | Source of truth. Every change is a commit. |
| Dataset `while404/gemma4-agent` (private) | Kaggle | Holds `submission.zip`, `BUILD_INFO.txt` and `dev_set.txt` for the latest build. |
| TEST notebook | Kaggle, GPU L4×4, internet off | A copy of the official Getting Started notebook, pointed at the dataset. Runs the agent on the dev set. |
| SUBMIT notebook | Kaggle, CPU, internet off | Copies `submission.zip` from the dataset to `/kaggle/working/`. This is what gets submitted. |

## One-time setup

### Kaggle CLI

```bash
uv tool install kaggle
kaggle --version
```

If `kaggle` isn't found, run `uv tool update-shell` and open a new terminal.

### API token

On kaggle.com, go to your profile picture → Settings → API. Do this yourself; the token is a password.

- **New-style token** ("Generate New Token"): copy it, then in Terminal run
  `mkdir -p ~/.kaggle && pbpaste > ~/.kaggle/access_token && chmod 600 ~/.kaggle/access_token`
- **Legacy key** ("Create Legacy API Key"): it downloads `kaggle.json`. Move it with
  `mkdir -p ~/.kaggle && mv ~/Downloads/kaggle.json ~/.kaggle/ && chmod 600 ~/.kaggle/kaggle.json`

Check it works: `kaggle competitions files gemma-4-developer-agent`

### First build

```bash
scripts/fetch_data.sh                 # official files into data/
uv run scripts/init_submission.py     # submission/ from the official sample
uv run scripts/pick_dev_set.py        # data/dev_set.txt
uv run scripts/pack.py                # validate + dist/submission.zip
scripts/push_kaggle.sh "baseline"     # creates the private dataset the first time
```

## Kaggle notebooks

### TEST notebook (GPU)

1. On the competition's Code tab, open the official "Getting Started" notebook and click **Copy & Edit**.
2. In the right panel, set Accelerator to **GPU L4 x4** and turn Internet **off**.
3. **Add Input** → Datasets → Your Work → `gemma4-agent`.
4. Make the two cell changes in `notebooks/test_cells.md`: point the harness at our agent, and run only the dev set.
5. **Save Version** → Save & Run All. It runs in the background; open the version's log and output when it finishes.

GPU quota is used at 2× the normal rate on L4×4. A 20-task run at about 5 minutes per task takes about 100 minutes and uses about 3.3 hours of quota. Check what's left under Settings before each run.

### SUBMIT notebook (CPU)

1. Reuse the notebook that built the baseline, or create a new one. Accelerator **None**, Internet **off**.
2. **Add Input** → `gemma4-agent`.
3. Replace its code with `notebooks/submit_cell.py`.
4. **Save Version** → Save & Run All. Check the output contains `submission.zip`.
5. From the saved version (or the competition's Submit button), submit `submission.zip`.

## The loop

1. Edit `submission/`. Change one thing at a time so you know what caused a difference.
2. `uv run scripts/pack.py`. It refuses to build if the agent breaks a rule it can check.
3. `scripts/push_kaggle.sh "short description"`.
4. TEST notebook: update the dataset input to the latest version, Save Version, wait.
5. Read the failing transcripts, then add a row to `experiments/log.md` and commit.
6. Submit only when the dev score clearly beats the last submitted build. Tag it: `git tag sub-YYYY-MM-DD`.

## Gotchas

- **Dataset versions are pinned.** A notebook keeps using the dataset version it was attached to. After every push, open the notebook editor and update the input (three-dot menu next to the dataset in the Input panel). Both notebooks print `BUILD_INFO.txt`; compare it with your local `dist/BUILD_INFO.txt` before trusting a result.
- **One submission per day, and errors count.** Run the TEST notebook first. Never submit a build that hasn't been packed by `pack.py`.
- **The 12-hour limit is for the whole run.** `pack.py` warns when the per-task budget times 120 tasks gets close to it.
- **Dev score is noisy.** With 20 tasks, one task is 5 points. Treat differences of one or two tasks as noise; confirm big changes on a second run or a bigger set.
- **Keep the repo private** until Dec 2, 2026.
