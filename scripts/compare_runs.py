#!/usr/bin/env python3
"""Compare TEST runs task by task, and estimate what the real grader would say.

  uv run scripts/compare_runs.py results/test-A results/test-B [...]   (oldest first)
  options: --ids ID [ID ...] to compare only those tasks

Only tasks present in every run are compared. Per task it prints whether each run
resolved it, then for the LAST run: minutes, tool calls, longest reply (tokens),
read_file calls (re-reads), time of the first source edit, whether the fix matches
the gold patch, sandbox problems seen in the test output, and the error.

"Matches gold" compares, per file, what each diff removes and adds, with whitespace
and the part shared by the removed and added text trimmed away. Scratch scripts and
test files are ignored. It is a heuristic: a match means the fix is very likely
right; a mismatch does not prove it wrong.

Real-grader estimate = resolved + failed tasks whose fix matches gold. Those failed
only because the Kaggle sandbox differs from the real grader (docs/harness-notes.md).
"""
import argparse
import collections
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRATCH = re.compile(r"(^|/)(repro|reproduce|verify|check|dummy)\w*\.py$|(^|/)test_[^/]*$|(^|/)tests?/")
EDIT_TOOLS = {"edit_file", "write_file"}


def load_gold() -> dict[str, str]:
    path = ROOT / "data" / "tasks.jsonl"
    if not path.exists():
        return {}
    return {r["instance_id"]: r["patch"] for r in map(json.loads, path.read_text().splitlines())}


def changes(patch: str) -> dict[str, tuple[str, str]]:
    """Per source file: (removed, added), whitespace removed, shared start and end trimmed."""
    rem, add, cur = collections.defaultdict(list), collections.defaultdict(list), None
    for line in patch.splitlines():
        if line.startswith("diff --git"):
            cur = None
            continue
        m = re.match(r"^(?:---|\+\+\+) [ab]/(\S+)", line)
        if m:
            cur = m.group(1)
            continue
        if line.startswith(("--- ", "+++ ")) or cur is None or SCRATCH.search(cur):
            continue
        if line.startswith("-"):
            rem[cur].append(line[1:])
        elif line.startswith("+"):
            add[cur].append(line[1:])
    out = {}
    for f in set(rem) | set(add):
        r = re.sub(r"\s+", "", "".join(rem[f]))
        a = re.sub(r"\s+", "", "".join(add[f]))
        i = 0
        while i < min(len(r), len(a)) and r[i] == a[i]:
            i += 1
        j = 0
        while j < min(len(r), len(a)) - i and r[-1 - j] == a[-1 - j]:
            j += 1
        if r[i:len(r) - j] or a[i:len(a) - j]:
            out[f] = (r[i:len(r) - j], a[i:len(a) - j])
    return out


def gold_match(run: Path, tid: str, gold: dict[str, str]) -> str:
    p = run / "results" / "patches" / f"{tid}.patch"
    mine = changes(p.read_text(errors="replace")) if p.exists() else {}
    if not mine:
        return "no fix"
    if tid not in gold:
        return "?"
    return "same" if mine == changes(gold[tid]) else "differs"


def sandbox_flags(run: Path, tid: str) -> str:
    """Known differences between the Kaggle sandbox and the real grader, seen in the test output."""
    p = run / "results" / "test_outputs" / f"{tid}.log"
    if not p.exists():
        return ""
    text = p.read_text(errors="replace")
    flags = [m for m in ("inline_snapshot", "dirty_equals") if f"No module named '{m}'" in text]
    if re.search(r"FAILED tests/test_syntax\.py::(test_from_path|test_syntax_guess_lexer)", text):
        flags.append("pygments")
    return ",".join(flags)


def trace_stats(run: Path, tid: str) -> dict:
    st = {"reads": 0, "rereads": 0, "maxtok": 0, "first_edit": None, "pyc_err": 0,
          "budget": False, "get_status": 0, "malformed": 0, "out_tok": 0}
    p = run / "results" / "traces" / f"trace_{tid}.json"
    if not p.exists():
        return st
    seen = collections.Counter()
    for s in json.loads(p.read_text()).get("steps") or []:
        if s.get("source") != "agent":
            continue
        t = (s.get("extra") or {}).get("elapsed_s") or 0
        st["maxtok"] = max(st["maxtok"], (s.get("metrics") or {}).get("completion_tokens") or 0)
        st["out_tok"] += (s.get("metrics") or {}).get("completion_tokens") or 0
        obs = (s.get("observation") or {}).get("content") or ""
        if "budget exhausted" in obs:
            st["budget"] = True
        if "mandatory input parameters" in obs or re.search(r"not found in sandbox", obs) and "`" in obs:
            st["malformed"] += 1
        for c in s.get("tool_calls") or []:
            fn, args = c.get("function_name"), c.get("arguments") or {}
            if fn == "read_file":
                st["reads"] += 1
                seen[str(args.get("filepath"))] += 1
            elif fn == "get_status":
                st["get_status"] += 1
            elif fn == "run_command" and re.search(r"python3? -c", str(args.get("command", ""))) \
                    and '"status": "error"' in obs:
                st["pyc_err"] += 1
            elif fn in EDIT_TOOLS and st["first_edit"] is None and '"status": "ok"' in obs \
                    and not SCRATCH.search(str(args.get("filepath") or "")):
                st["first_edit"] = t
    st["rereads"] = sum(n - 1 for n in seen.values() if n > 1)
    return st


def load_rows(run: Path) -> dict[str, dict]:
    return {r["id"]: r for r in map(json.loads, (run / "run_tasks.jsonl").read_text().splitlines())}


def history(exclude: list[Path]) -> dict[str, list[int]]:
    """Per task, [resolved, runs] over every scorer-like TEST run in results/ except the ones compared."""
    hist: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    skip = {r.resolve() for r in exclude}
    for summary in sorted(ROOT.glob("results/test*/run_summary.json")):
        run = summary.parent
        if run.resolve() in skip or json.loads(summary.read_text()).get("sandbox") != "scorer-like":
            continue
        for tid, r in load_rows(run).items():
            hist[tid][0] += bool(r["resolved"])
            hist[tid][1] += 1
    return hist


def paired(first: dict, last: dict, ids: list[str], name0: str, name1: str, out0: dict, out1: dict) -> None:
    """Sign test on discordant tasks, and the paired difference in minutes and output tokens."""
    import math
    import statistics
    b = sum(1 for t in ids if first[t]["resolved"] and not last[t]["resolved"])
    c = sum(1 for t in ids if last[t]["resolved"] and not first[t]["resolved"])
    n = b + c
    p = min(1.0, 2 * sum(math.comb(n, k) for k in range(0, min(b, c) + 1)) / 2 ** n) if n else 1.0
    print(f"\n{name1} vs {name0}: gained {c}, lost {b}, sign test p = {p:.2f} "
          f"(identical files disagree on about 9% of tasks, so expect about {0.09 * len(ids):.0f} flips from noise).")
    for label, f in (("minutes", lambda r, t: r[t]["duration_seconds"] / 60), ("output tokens", None)):
        if f is None:
            d = [out1[t] - out0[t] for t in ids]
        else:
            d = [f(last, t) - f(first, t) for t in ids]
        if len(d) > 1:
            m, se = statistics.mean(d), statistics.stdev(d) / math.sqrt(len(d))
            print(f"  {label} per task: {m:+.2f} (95% interval {m - 2 * se:+.2f} to {m + 2 * se:+.2f})")


def build_of(run: Path) -> str:
    info = run / "BUILD_INFO.txt"
    return info.read_text().split()[1] if info.exists() else run.name


def main() -> None:
    ap = argparse.ArgumentParser(description="Compare TEST runs task by task.")
    ap.add_argument("runs", type=Path, nargs="+", help="results/test-<time> folders, oldest first")
    ap.add_argument("--ids", nargs="+", help="only these task ids")
    args = ap.parse_args()
    gold = load_gold()
    rows = {run: load_rows(run) for run in args.runs}
    ids = [t for t in rows[args.runs[0]] if all(t in r for r in rows.values())]
    if args.ids:
        ids = [t for t in ids if t in args.ids]
    names = [build_of(run) for run in args.runs]
    last = args.runs[-1]
    print(f"{len(ids)} tasks in all runs. Runs: {' -> '.join(names)}. Details are for {names[-1]}.\n")
    hist = history(args.runs)
    print(f"{'task':15} {'resolved':>{2 * len(names)}} {'hist':>5}  {'min':>4} {'calls':>5} {'out':>6} {'maxtok':>6} "
          f"{'reads(re)':>9} {'1st edit':>8} {'gold':>7} {'sandbox':16} error")
    for tid in ids:
        res = " ".join("Y" if rows[run][tid]["resolved"] else "." for run in args.runs)
        r, st = rows[last][tid], trace_stats(last, tid)
        fe = f"{st['first_edit']:.0f}s" if st["first_edit"] is not None else "none"
        h = hist.get(tid, [0, 0])
        print(f"{tid:15} {res:>{2 * len(names)}} {f'{h[0]}/{h[1]}':>5}  {r['duration_seconds'] / 60:4.1f} {r['tool_calls']:5} {st['out_tok']:6} "
              f"{st['maxtok']:6} {st['reads']:>4}({st['rereads']:>3}) {fe:>8} {gold_match(last, tid, gold):>7} "
              f"{sandbox_flags(last, tid):16} {(r.get('error') or '')[:40]}")
    print()
    outs: dict = {}
    for run, name in zip(args.runs, names):
        tot = collections.Counter()
        for tid in ids:
            r, st = rows[run][tid], trace_stats(run, tid)
            tot["resolved"] += bool(r["resolved"])
            tot["gold_failed"] += (not r["resolved"]) and gold_match(run, tid, gold) == "same"
            tot["minutes"] += r["duration_seconds"] / 60
            tot["no_edit"] += st["first_edit"] is None
            for k in ("reads", "rereads", "pyc_err", "budget", "get_status", "malformed", "out_tok"):
                tot[k] += st[k]
            outs.setdefault(run, {})[tid] = st["out_tok"]
        n = len(ids) or 1
        print(f"{name}: resolved {tot['resolved']}/{len(ids)}, real-grader estimate "
              f"{tot['resolved'] + tot['gold_failed']}/{len(ids)} (+{tot['gold_failed']} gold-matching fixes "
              f"failed in the sandbox), avg {tot['minutes'] / n:.2f} min, {tot['out_tok'] / n:.0f} output tokens, no source edit {tot['no_edit']}, "
              f"reads {tot['reads']} (re-reads {tot['rereads']}), python -c errors {tot['pyc_err']}, "
              f"call-budget hits {tot['budget']}, malformed calls {tot['malformed']}, get_status {tot['get_status']}")

    if len(args.runs) > 1:
        first, lastr = args.runs[0], args.runs[-1]
        paired(rows[first], rows[lastr], ids, names[0], names[-1], outs[first], outs[lastr])


if __name__ == "__main__":
    main()
