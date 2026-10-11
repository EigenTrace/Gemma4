#!/usr/bin/env python3
"""Print a readable transcript of one task from a TEST run's trace file.

  uv run scripts/show_trace.py results/test-*/results/traces/trace_<id>.json
  uv run scripts/show_trace.py results/test-<time>            # one-line summary per task
  options: --width N (truncate long text, default 300), --full (no truncation)

Each step shows the elapsed time, what the model said, the tool it called and
what came back, so you can see where a failed task went wrong.
"""
import argparse
import collections
import json
import sys
from pathlib import Path


def short(text, width: int | None) -> str:
    text = " ".join(str(text).split())
    return text if width is None or len(text) <= width else text[: width - 3] + "..."


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def summarize(trace: dict) -> dict:
    steps = trace.get("steps") or []
    calls = collections.Counter()
    errors = 0
    last = 0.0
    for s in steps:
        for c in s.get("tool_calls") or []:
            calls[c.get("function_name")] += 1
            last = max(last, (c.get("extra") or {}).get("elapsed_s") or 0)
        obs = (s.get("observation") or {}).get("content") or ""
        if '"status": "error"' in obs:
            errors += 1
        last = max(last, (s.get("extra") or {}).get("elapsed_s") or 0)
    m = trace.get("final_metrics") or {}
    return {"steps": len(steps), "calls": calls, "tool_errors": errors, "last_s": last,
            "prompt_tokens": m.get("total_prompt_tokens"), "completion_tokens": m.get("total_completion_tokens"),
            "submitted": calls.get("submit_patch", 0) > 0}


def show(path: Path, width: int | None) -> None:
    trace = load(path)
    for s in trace.get("steps") or []:
        t = (s.get("extra") or {}).get("elapsed_s")
        head = f"[{t:6.1f}s]" if isinstance(t, (int, float)) else "[   -   ]"
        src = s.get("source")
        if src in ("system", "user"):
            print(f"{head} {src.upper()}: {short(s.get('message', ''), width)}")
            continue
        tok = s.get("metrics") or {}
        print(f"{head} MODEL ({tok.get('completion_tokens', '?')} tok out, {tok.get('prompt_tokens', '?')} in): "
              f"{short(s.get('message', ''), width)}")
        for c in s.get("tool_calls") or []:
            print(f"           -> {c.get('function_name')}({short(json.dumps(c.get('arguments')), width)})")
        obs = (s.get("observation") or {}).get("content")
        if obs:
            print(f"           <- {short(obs, width)}")
    sm = summarize(trace)
    print(f"\n{sm['steps']} steps, {sum(sm['calls'].values())} tool calls {dict(sm['calls'])}, "
          f"{sm['tool_errors']} tool errors, last activity at {sm['last_s']:.0f}s, "
          f"tokens in/out {sm['prompt_tokens']}/{sm['completion_tokens']}, "
          f"submitted: {sm['submitted']}")


def table(run_dir: Path) -> None:
    rows = {}
    tasks_file = run_dir / "run_tasks.jsonl"
    if tasks_file.exists():
        for line in tasks_file.read_text().splitlines():
            r = json.loads(line)
            rows[r["id"]] = r
    for tp in sorted(run_dir.rglob("trace_*.json")):
        tid = tp.stem.removeprefix("trace_")
        sm = summarize(load(tp))
        r = rows.get(tid, {})
        print(f"{tid:16} resolved={str(r.get('resolved')):5} patch={r.get('patch_chars', '?'):>5} "
              f"calls={sum(sm['calls'].values()):>3} errors={sm['tool_errors']:>2} "
              f"out_tokens={sm['completion_tokens']} submitted={sm['submitted']} "
              f"{('error: ' + r['error']) if r.get('error') else ''}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Readable transcript of a TEST-run trace.")
    ap.add_argument("path", type=Path, help="a trace_<id>.json file, or a results/test-<time> folder")
    ap.add_argument("--width", type=int, default=300)
    ap.add_argument("--full", action="store_true")
    args = ap.parse_args()
    if args.path.is_dir():
        table(args.path)
    elif args.path.is_file():
        show(args.path, None if args.full else args.width)
    else:
        sys.exit(f"not found: {args.path}")


if __name__ == "__main__":
    main()
