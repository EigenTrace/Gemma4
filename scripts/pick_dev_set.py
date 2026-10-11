#!/usr/bin/env python3
"""Pick a fixed dev set of task IDs from data/tasks.jsonl and write data/dev_set.txt.

The same dev set is used for every TEST run, so scores are comparable between
builds. Tasks are drawn from each repo in proportion to its share of tasks.jsonl
(stratified sampling), and the file lists them interleaved across repos, so
"the first N" is always a mixed sample too.

Usage: uv run scripts/pick_dev_set.py [--n 20] [--repos all|fastapi,rich] [--seed 0]
"""
import argparse
import collections
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def allocate(n: int, sizes: dict[str, int]) -> dict[str, int]:
    """Split n across groups in proportion to their sizes (largest remainder)."""
    total = sum(sizes.values())
    exact = {k: n * v / total for k, v in sizes.items()}
    alloc = {k: min(int(x), sizes[k]) for k, x in exact.items()}
    for k in sorted(sizes, key=lambda k: exact[k] - int(exact[k]), reverse=True):
        if sum(alloc.values()) >= n:
            break
        if alloc[k] < sizes[k]:
            alloc[k] += 1
    return alloc


def main() -> None:
    ap = argparse.ArgumentParser(description="Pick a fixed, stratified dev set of task IDs.")
    ap.add_argument("--n", type=int, default=20, help="number of tasks (default 20)")
    ap.add_argument("--repos", default="all", help="'all' or comma-separated repo name parts, e.g. fastapi,rich")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=str(ROOT / "data" / "dev_set.txt"))
    args = ap.parse_args()

    files = sorted((ROOT / "data").rglob("tasks.jsonl"))
    if not files:
        sys.exit("No tasks.jsonl under data/. Run scripts/fetch_data.sh first.")
    tasks = [json.loads(line) for line in files[0].read_text().splitlines() if line.strip()]

    by_repo = collections.defaultdict(list)
    for t in tasks:
        by_repo[t["repo"]].append(t["instance_id"])
    print(f"{len(tasks)} tasks in {files[0].relative_to(ROOT)}:")
    for repo, ids in sorted(by_repo.items(), key=lambda kv: -len(kv[1])):
        print(f"  {len(ids):4d}  {repo}")

    wanted = [w.strip().lower() for w in args.repos.split(",") if w.strip()]
    if wanted != ["all"]:
        by_repo = {r: ids for r, ids in by_repo.items() if any(w in r.lower() for w in wanted)}
    if not by_repo:
        sys.exit(f"No repos match {args.repos!r}.")

    rng = random.Random(args.seed)
    alloc = allocate(args.n, {r: len(ids) for r, ids in by_repo.items()})
    picks = {r: rng.sample(sorted(ids), alloc[r]) for r, ids in by_repo.items()}

    # Interleave repos, largest first, so any prefix of the file is a mixed sample
    order: list[str] = []
    queues = [picks[r] for r in sorted(picks, key=lambda r: -len(by_repo[r]))]
    while any(queues):
        for q in queues:
            if q:
                order.append(q.pop(0))

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(order) + "\n")
    print(f"Wrote {len(order)} task IDs to {out}")
    print("  " + ", ".join(f"{r}: {alloc[r]}" for r in sorted(alloc, key=lambda r: -alloc[r]) if alloc[r]))


if __name__ == "__main__":
    main()
