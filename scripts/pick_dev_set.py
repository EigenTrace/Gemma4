#!/usr/bin/env python3
"""Pick a fixed dev set of task IDs from data/**/tasks.jsonl and write data/dev_set.txt.

The same dev set is used for every TEST run, so scores are comparable between builds.
The default draws evenly from the FastAPI and Rich tasks, which are quick to set up
and test. Use --repos all for a sample across every repo.

Usage: uv run scripts/pick_dev_set.py [--n 20] [--repos fastapi,rich] [--seed 0]
"""
import argparse
import collections
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def task_id(t: dict) -> str:
    return str(t.get("instance_id") or t.get("id") or "")


def repo_of(t: dict) -> str:
    for key in ("repo", "repository", "repo_name"):
        if isinstance(t.get(key), str):
            return t[key]
    m = re.match(r"(.+?)__(.+)-\d+$", task_id(t))  # SWE-bench style: owner__repo-123
    return f"{m[1]}/{m[2]}" if m else "unknown"


def main() -> None:
    ap = argparse.ArgumentParser(description="Pick a fixed dev set of task IDs.")
    ap.add_argument("--n", type=int, default=20, help="number of tasks (default 20)")
    ap.add_argument("--repos", default="fastapi,rich", help="comma-separated repo name parts, or 'all'")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=str(ROOT / "data" / "dev_set.txt"))
    args = ap.parse_args()

    files = sorted((ROOT / "data").rglob("tasks.jsonl"))
    if not files:
        sys.exit("No tasks.jsonl under data/. Run scripts/fetch_data.sh first.")
    tasks = [json.loads(line) for line in files[0].read_text().splitlines() if line.strip()]
    print(f"{len(tasks)} tasks in {files[0].relative_to(ROOT)}; fields: {sorted(tasks[0])}")

    repo_by_id = {task_id(t): repo_of(t) for t in tasks}
    by_repo = collections.defaultdict(list)
    for tid, repo in repo_by_id.items():
        by_repo[repo].append(tid)
    print("Tasks per repo:")
    for repo, ids in sorted(by_repo.items(), key=lambda kv: -len(kv[1])):
        print(f"  {len(ids):4d}  {repo}")

    wanted = [w.strip().lower() for w in args.repos.split(",") if w.strip()]
    if wanted != ["all"]:
        by_repo = {r: ids for r, ids in by_repo.items() if any(w in r.lower() for w in wanted)}
    if not by_repo:
        sys.exit(f"No repos match {args.repos!r}. Pick from the list above, or use --repos all.")

    # Round-robin across repos so no single repo dominates the dev set
    rng = random.Random(args.seed)
    pools = {r: rng.sample(ids, len(ids)) for r, ids in sorted(by_repo.items())}
    chosen: list[str] = []
    while len(chosen) < args.n and any(pools.values()):
        for r in sorted(pools):
            if pools[r] and len(chosen) < args.n:
                chosen.append(pools[r].pop())

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(sorted(chosen)) + "\n")
    counts = collections.Counter(repo_by_id[i] for i in chosen)
    print(f"Wrote {len(chosen)} task IDs to {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}")
    print("  " + ", ".join(f"{r}: {c}" for r, c in sorted(counts.items())))


if __name__ == "__main__":
    main()
