# SUBMIT notebook (CPU, internet off). Inputs: the competition + the private dataset gemma4-agent.
# Copies the packed agent to /kaggle/working/submission.zip, which is what Kaggle submits.
# Written without indented blocks so it pastes cleanly into the Kaggle editor.
import glob, shutil, tempfile, zipfile
from pathlib import Path

# submit reads the gemma4-agent dataset, submit2 reads gemma4-agent-sub2; each notebook attaches only one
DS = min((Path(p) for p in glob.glob("/kaggle/input/**/gemma4-agent*", recursive=True) if Path(p).is_dir()), key=lambda p: len(p.parts))
OUT = Path("/kaggle/working/submission.zip")
EXTRAS = ("BUILD_INFO.txt", "dev_set.txt", "dataset-metadata.json")
zips = sorted(DS.rglob("submission.zip"))

# Case 1: the zip is in the dataset as uploaded
_ = shutil.copy(zips[0], OUT) if zips else None

# Case 2: Kaggle unpacked the zip on upload, so rebuild it from the folder that holds agent.yaml
src = None if zips else min(DS.rglob("agent.yaml"), key=lambda p: len(p.parts)).parent
tmp = Path(tempfile.mkdtemp()) / "agent"
_ = shutil.copytree(src, tmp, ignore=shutil.ignore_patterns(*EXTRAS)) if src else None
_ = shutil.make_archive(str(OUT.with_suffix("")), "zip", tmp) if src else None

names = zipfile.ZipFile(OUT).namelist()
print((DS / "BUILD_INFO.txt").read_text() if (DS / "BUILD_INFO.txt").exists() else "no BUILD_INFO.txt in the dataset")
print("source:", zips[0] if zips else src)
print(names)
assert "agent.yaml" in names, "agent.yaml must be at the root of submission.zip"
