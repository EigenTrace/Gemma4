"""Classify every local task-run by failure mode, using the gold patches in data/tasks.jsonl.

Usage: python3 scripts/failure_modes.py [run_dir_glob ...]
Default: every results/test*-2026112[5-8]* run that has run_tasks.jsonl.

Modes (unresolved runs):
  no_edit_timeout   no patch, session timed out
  no_edit           no patch, agent stopped on its own (or call budget)
  wrong_file        patch edits no source file that the gold patch edits
  right_file_fail   patch edits a gold source file, hidden tests still fail
  collect_err       (sub-flag) pytest exit code 2 = tests could not even import/collect
"""
import glob, json, os, re, sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
gold = {}
for line in open(os.path.join(ROOT, 'data/tasks.jsonl')):
    t = json.loads(line)
    gold[t['instance_id']] = t


def files_in(patch):
    out = {m.group(1) for m in re.finditer(r'^diff --git a/(\S+) b/', patch or '', re.M)}
    out |= {m.group(1) for m in re.finditer(r'^\+\+\+ b/(\S+)', patch or '', re.M)}
    out |= {m.group(1) for m in re.finditer(r'^--- a/(\S+)', patch or '', re.M)}
    return out


def is_test(path):
    p = path.lower()
    return '/tests/' in '/' + p or os.path.basename(p).startswith('test_') or p.startswith('tests/') or 'conftest' in p


def first_edit_step(trace_path):
    """Index (1-based, counting tool calls) of the first edit/write call, or None."""
    try:
        tr = json.load(open(trace_path))
    except Exception:
        return None
    n = 0
    for st in tr.get('steps', []):
        for tc in st.get('tool_calls') or []:
            n += 1
            if tc.get('function_name') in ('edit_file', 'write_file'):
                path = str((tc.get('arguments') or {}).get('filepath', ''))
                if path.endswith('.py') and not is_test(path) and 'repro' not in path:
                    return (n, round((tc.get('extra') or {}).get('elapsed_s', 0)))
    return None


def main():
    pats = sys.argv[1:] or [os.path.join(ROOT, 'results/test*-2026112[5-8]*')]
    runs = sorted({d for p in pats for d in glob.glob(p) if os.path.exists(os.path.join(d, 'run_tasks.jsonl'))})
    modes = Counter()
    per_task = defaultdict(lambda: [0, 0])
    edit_steps = {'resolved': [], 'unresolved': []}
    collect = 0
    rows = 0
    for d in runs:
        for line in open(os.path.join(d, 'run_tasks.jsonl')):
            r = json.loads(line)
            iid = r['id']
            if iid not in gold:
                continue
            rows += 1
            per_task[iid][1] += 1
            pfile = os.path.join(d, 'results/patches', iid + '.patch')
            patch = open(pfile).read() if os.path.exists(pfile) else ''
            tfile = os.path.join(d, 'results/traces', 'trace_' + iid + '.json')
            fe = first_edit_step(tfile)
            if r['resolved']:
                per_task[iid][0] += 1
                modes['RESOLVED'] += 1
                edit_steps['resolved'].append(fe)
                continue
            edit_steps['unresolved'].append(fe)
            if r.get('test_exit_code') == 2:
                collect += 1
            if not patch.strip() and not r.get('patch_chars'):
                modes['no_edit_timeout' if 'timeout' in str(r.get('error') or '').lower() else 'no_edit'] += 1
                continue
            g = {f for f in files_in(gold[iid]['patch']) if not is_test(f)}
            a = {f for f in files_in(patch) if not is_test(f)}
            modes['right_file_fail' if (g & a) else 'wrong_file'] += 1
    print(f'{len(runs)} runs, {rows} task-runs')
    for k, v in modes.most_common():
        print(f'  {k:18s} {v:4d}  {100*v/rows:5.1f}%')
    print(f'  (pytest exit 2 among unresolved: {collect})')
    for k, v in edit_steps.items():
        vals = [x for x in v if x is not None]
        none = sum(1 for x in v if x is None)
        if vals:
            calls = sorted(x[0] for x in vals)
            secs = sorted(x[1] for x in vals)
            q = lambda a, f: a[min(len(a) - 1, int(f * len(a)))]
            print(f'  first source edit, {k}: call# median {q(calls,.5)} (p75 {q(calls,.75)}), '
                  f'sec median {q(secs,.5)} (p75 {q(secs,.75)}), n={len(vals)}, never={none}')
    flaky = sorted(((s / n, iid, s, n) for iid, (s, n) in per_task.items() if 0 < s < n), reverse=True)
    never = sum(1 for s, n in per_task.values() if s == 0)
    always = sum(1 for s, n in per_task.values() if s == n)
    print(f'tasks: always={always} flaky={len(flaky)} never={never}')
    for rate, iid, s, n in flaky:
        print(f'  {iid:28s} {s}/{n}')


if __name__ == '__main__':
    main()
