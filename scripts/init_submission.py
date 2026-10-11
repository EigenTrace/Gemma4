#!/usr/bin/env python3
"""Start submission/ from the official sample agent.

Copies data/**/sample_submission to submission/ without the placeholder LoRA
adapters, removes the adapter lines that pointed at them, and writes a
realistic time budget into eval_config.yaml.

Usage: uv run scripts/init_submission.py [--force]
"""
import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

BUDGET = """\
evaluation:
  timeout_seconds: 180   # per tool call
  max_tool_calls: 40     # submit_patch and get_status are free
  max_time_minutes: 4    # per task; ~120 tasks x (4 + setup) must fit in 12 h
  max_turns: 60
"""


def find_sample() -> Path:
    hits = [p.parent for p in (ROOT / "data").rglob("agent.yaml") if "sample_submission" in p.parts]
    if not hits:
        sys.exit("No sample agent under data/. Run scripts/fetch_data.sh first.")
    return min(hits, key=lambda p: len(p.parts))


def main() -> None:
    ap = argparse.ArgumentParser(description="Create submission/ from the official sample.")
    ap.add_argument("--force", action="store_true", help="replace an existing submission/ (your edits are lost)")
    args = ap.parse_args()

    src, dst = find_sample(), ROOT / "submission"
    if dst.exists():
        if not args.force:
            sys.exit(f"{dst.relative_to(ROOT)}/ already exists. Use --force to replace it.")
        shutil.rmtree(dst)

    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("adapters", ".*", "__pycache__"))

    for y in sorted([*dst.rglob("*.yaml"), *dst.rglob("*.yml")]):
        text = y.read_text()
        new = re.sub(r"^[ \t]*adapter:.*(\n|$)", "", text, flags=re.M)
        if new != text:
            y.write_text(new)
            print(f"removed adapter line from {y.relative_to(ROOT)}")

    (dst / "eval_config.yaml").write_text(BUDGET)

    print(f"Created {dst.relative_to(ROOT)}/ from {src.relative_to(ROOT)}/:")
    for p in sorted(dst.rglob("*")):
        if p.is_file():
            print(f"  {p.relative_to(dst)}")
    print("Next: uv run scripts/pack.py")


if __name__ == "__main__":
    main()
