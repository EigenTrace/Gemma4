# TEST notebook changes

Start from **Copy & Edit** of the official Getting Started notebook. Settings: GPU **L4 x4**, Internet **off**. Add the dataset `gemma4-agent` as an input. Then make two changes.

## Change 1: use our agent instead of the sample

Find the cell that points the harness at the sample agent (it sets the agent directory, around cell 2). Replace it with this cell. It keeps the name `AGENT_DIR`, so later cells work unchanged; if the notebook uses a different variable name, assign it from `AGENT_DIR`.

```python
# Unpack our agent from the private dataset into /kaggle/working/agent
import glob, shutil, zipfile
from pathlib import Path

DS = min((Path(p) for p in glob.glob("/kaggle/input/**/gemma4-agent", recursive=True)), key=lambda p: len(p.parts))
AGENT_DIR = Path("/kaggle/working/agent")
EXTRAS = ("BUILD_INFO.txt", "dev_set.txt", "dataset-metadata.json")
shutil.rmtree(AGENT_DIR, ignore_errors=True)
zips = sorted(DS.rglob("submission.zip"))
_ = zipfile.ZipFile(zips[0]).extractall(AGENT_DIR) if zips else shutil.copytree(min(DS.rglob("agent.yaml"), key=lambda p: len(p.parts)).parent, AGENT_DIR, ignore=shutil.ignore_patterns(*EXTRAS))

DEV_IDS = set((DS / "dev_set.txt").read_text().split()) if (DS / "dev_set.txt").exists() else set()
print((DS / "BUILD_INFO.txt").read_text() if (DS / "BUILD_INFO.txt").exists() else "no BUILD_INFO.txt in the dataset")
print(f"{len(DEV_IDS)} dev tasks")
print(sorted(p.relative_to(AGENT_DIR).as_posix() for p in AGENT_DIR.rglob("*") if p.is_file()))
```

Check the printed build matches your local `dist/BUILD_INFO.txt`. If it doesn't, the notebook is still on an old dataset version: update the input and rerun.

## Change 2: run only the dev set

Find the cell that chooses which tasks to run (around cell 5, where `SAMPLE_TASKS` is set) and replace the selection with:

```python
SAMPLE_TASKS = [t for t in tasks if t.instance_id in DEV_IDS]
print(len(SAMPLE_TASKS), "tasks selected")
```

If that prints 0, the task objects use a different field name; print `tasks[0]` and adjust.

## After the run

Write down, in `experiments/log.md`: tasks resolved out of the dev set, average minutes per task, and a failure bucket for each failed task (from its transcript).
