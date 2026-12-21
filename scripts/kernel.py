#!/usr/bin/env python3
"""Run the TEST and SUBMIT notebooks on Kaggle from the command line.

  uv run scripts/kernel.py push test [--limit N] [--ids ID ...]  start a GPU run on the dev set
  uv run scripts/kernel.py status test                            is it queued, running, done?
  uv run scripts/kernel.py fetch test [--wait]                    download the run's output to results/
  uv run scripts/kernel.py push submit                            CPU notebook that outputs submission.zip

The notebooks are generated from notebooks/*.py (cells split on '# %%' lines),
so their code lives in git like everything else. Each push starts a new run
(a new notebook version) using the latest version of the gemma4-agent dataset.
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KUSER = os.environ.get("KUSER", "while404")
DATASET = f"{KUSER}/gemma4-agent"            # what SUBMIT packs: changes only when a build is submitted
DEV_DATASET = f"{KUSER}/gemma4-agent-dev"    # what TEST runs read: SLUG=gemma4-agent-dev scripts/push_kaggle.sh
COMP = "gemma-4-developer-agent"
# TEST: the harness wheels are built for Python 3.12, and Kaggle's newest image has 3.13, so pin
# the image the official Getting Started notebook uses (from its kernel-metadata.json).
GPU_IMAGE = ("gcr.io/kaggle-private-byod/python@sha256:"
             "37c64f7dd9c54116ecd1bcc88817c5469b88387388fade02bfa8bf3fc647d461")
# SUBMIT: the CPU image of a public notebook that scores with the same copy-the-zip approach
# (verracodeguacas/gemma-4-agent-budget-fit-single-agent, public score 0.18).
CPU_IMAGE = ("gcr.io/kaggle-images/python@sha256:"
             "81b1e7c4b4f0f2a7e0a33943c95754b1b7af6b30d65221633a284b6b601cd84a")
KERNELS = {
    "test": {
        "slug": "gemma4-agent-test",
        "source": ROOT / "notebooks" / "test_notebook.py",
        "enable_gpu": True,
        "machine_shape": "NvidiaL4",
        # The two Local Eval datasets (Apache 2.0) give the notebook a scorer-like sandbox (cell 3b).
        "build_dataset": DEV_DATASET,
        "dataset_sources": ["metric/gemma-4-developer-agent-wheelhouse", DEV_DATASET,
                            "zbigniewkirchner/gemma-4-agent-local-eval-wheels",
                            "zbigniewkirchner/gemma-4-agent-local-eval-pythons"],
        "model_sources": ["google/gemma-4/Other/gemma-4-31b-it-qat-w4a16-ct/2"],
        "docker_image": GPU_IMAGE,
    },
    "submit": {
        "slug": "gemma4-agent-submit",
        "source": ROOT / "notebooks" / "submit_cell.py",
        "enable_gpu": False,
        "build_dataset": DATASET,
        "dataset_sources": [DATASET],
        "model_sources": [],
        "docker_image": CPU_IMAGE,
    },
}
OUTPUT_PATTERN = r"(BUILD_INFO|run_summary|run_tasks|trace_|\.patch$|\.log$|\.yaml$|\.md$)"
# A second TEST notebook, so two builds can run side by side (each slug keeps only its latest output).
KERNELS["test2"] = {**KERNELS["test"], "slug": "gemma4-agent-test2"}
# A second SUBMIT notebook on its own dataset, so preparing the next build never touches the inputs
# of a submission that is still waiting to be scored. Alternate submit and submit2.
KERNELS["submit2"] = {**KERNELS["submit"], "slug": "gemma4-agent-submit2",
                      "build_dataset": f"{KUSER}/gemma4-agent-sub2", "dataset_sources": [f"{KUSER}/gemma4-agent-sub2"]}


def kaggle(*args: str, capture: bool = False) -> str:
    exe = shutil.which("kaggle") or str(Path.home() / ".local" / "bin" / "kaggle")
    res = subprocess.run([exe, *args], capture_output=capture, text=True)
    if res.returncode != 0:
        sys.exit(f"kaggle {' '.join(args)} failed:\n{(res.stderr or '') + (res.stdout or '')}")
    return res.stdout or ""


def to_notebook(py_text: str) -> dict:
    cells, kind, buf = [], "code", []

    def flush():
        text = "\n".join(buf).strip("\n")
        if text:
            if kind == "markdown":
                text = "\n".join(re.sub(r"^# ?", "", line) for line in text.splitlines())
                cells.append({"cell_type": "markdown", "metadata": {}, "source": text})
            else:
                cells.append({"cell_type": "code", "metadata": {}, "source": text,
                              "execution_count": None, "outputs": []})

    for line in py_text.splitlines():
        m = re.match(r"^# %%(\s*\[markdown\])?", line)
        if m:
            flush()
            kind, buf = ("markdown" if m.group(1) else "code"), []
        else:
            buf.append(line)
    flush()
    return {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python",
                                                        "name": "python3"}}, "nbformat": 4, "nbformat_minor": 5}


def wait_for_dataset(dataset: str, max_wait: int = 600) -> None:
    for _ in range(max_wait // 15):
        status = kaggle("datasets", "status", dataset, capture=True).strip().lower()
        if "ready" in status:
            return
        print(f"dataset {dataset}: {status}; waiting...")
        time.sleep(15)
    sys.exit(f"dataset {dataset} not ready after {max_wait} s")


def push(name: str, limit: int | None, ids: list[str] | None) -> None:
    k = KERNELS[name]
    text = k["source"].read_text()
    if name.startswith("test"):
        for var, val in (("LIMIT", limit), ("TASK_IDS", ids)):
            text, n = re.subn(rf"^{var} = None", f"{var} = {val!r}", text, count=1, flags=re.M)
            if n != 1:
                sys.exit(f"{k['source'].name} must contain a line starting with '{var} = None'")
    out = ROOT / "dist" / "kernels" / name
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    (out / f"{k['slug']}.ipynb").write_text(json.dumps(to_notebook(text), indent=1))
    meta = {
        "id": f"{KUSER}/{k['slug']}",
        "title": k["slug"],
        "code_file": f"{k['slug']}.ipynb",
        "language": "python",
        "kernel_type": "notebook",
        "is_private": True,
        "enable_gpu": k["enable_gpu"],
        "enable_tpu": False,
        "enable_internet": False,
        "dataset_sources": k["dataset_sources"],
        "competition_sources": [COMP],
        "kernel_sources": [],
        "model_sources": k["model_sources"],
        "docker_image": k["docker_image"],
    }
    if k.get("machine_shape"):
        meta["machine_shape"] = k["machine_shape"]
    (out / "kernel-metadata.json").write_text(json.dumps(meta, indent=2))

    wait_for_dataset(k["build_dataset"])
    print(kaggle("kernels", "push", "-p", str(out), capture=True).strip())
    print(f"https://www.kaggle.com/code/{KUSER}/{k['slug']}")


def status(name: str) -> str:
    text = kaggle("kernels", "status", f"{KUSER}/{KERNELS[name]['slug']}", capture=True).strip()
    print(text)
    return text.lower()


def fetch(name: str, wait: bool) -> None:
    while True:
        s = status(name)
        if any(w in s for w in ("complete", "error", "cancel")):
            break
        if not wait:
            sys.exit("Not finished yet. Run again later, or add --wait.")
        time.sleep(60)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
    dest = ROOT / "results" / f"{name}-{stamp}"
    dest.mkdir(parents=True, exist_ok=True)
    # Only what the analysis needs; the scorer-like sandbox leaves thousands of package files behind.
    kaggle("kernels", "output", f"{KUSER}/{KERNELS[name]['slug']}", "-p", str(dest), "-o", "-q",
           "--file-pattern", OUTPUT_PATTERN)
    print(f"Downloaded to {dest.relative_to(ROOT)}/")
    for f in ("BUILD_INFO.txt", "run_summary.json"):
        if (dest / f).exists():
            print(f"--- {f}\n{(dest / f).read_text().strip()}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Push, check and download the TEST/SUBMIT notebooks.")
    ap.add_argument("action", choices=["push", "status", "fetch"])
    ap.add_argument("name", choices=sorted(KERNELS))
    ap.add_argument("--limit", type=int, help="test: run only the first N dev tasks")
    ap.add_argument("--ids", nargs="+", help="test: run these task IDs instead of the dev set")
    ap.add_argument("--wait", action="store_true", help="fetch: wait until the run finishes")
    args = ap.parse_args()
    if args.action == "push":
        push(args.name, args.limit, args.ids)
    elif args.action == "status":
        status(args.name)
    else:
        fetch(args.name, args.wait)


if __name__ == "__main__":
    main()
