# %% [markdown]
# # gemma4-agent TEST run
# Runs the latest build from the private dataset `gemma4-agent` on the dev set with the official harness
# (Phase 1: agent in the sandbox; Phase 2: hidden tests). Adapted from the official Getting Started notebook.
# Generated from `notebooks/test_notebook.py` by `scripts/kernel.py`; edit the .py file, not this notebook.

# %%
# 1. Install the harness from the offline wheelhouse (as in the official notebook)
import glob
import importlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

assert sys.version_info[:2] == (3, 12), f'The harness wheels need Python 3.12; this image has {sys.version}'

os.environ['LITELLM_LOCAL_MODEL_COST_MAP'] = 'True'
os.environ['TRANSFORMERS_NO_TF'] = '1'
os.environ['VLLM_WORKER_MULTIPROC_METHOD'] = 'spawn'
os.environ['VLLM_MEMORY_PROFILER_ESTIMATE_CUDAGRAPHS'] = '1'
os.environ['VLLM_ENGINE_READY_TIMEOUT_S'] = '1200'
os.environ['VLLM_NO_USAGE_STATS'] = '1'
os.environ['OTEL_SDK_DISABLED'] = 'true'
os.environ['PYTORCH_CUDA_ALLOC_CONF'] = 'expandable_segments:True'

WHEELHOUSE_DIR = Path('/kaggle/input/datasets/metric/gemma-4-developer-agent-wheelhouse')

# Remove broken cutlass .pth hooks if present
for pth_pattern in (
    '/usr/local/lib/python*/dist-packages/*cutlass*.pth',
    '/usr/local/lib/python*/site-packages/*cutlass*.pth',
):
    for pth in glob.glob(pth_pattern):
        try:
            os.unlink(pth)
        except OSError:
            pass

# Restore PEP 440 '+cu128' wheel filenames stripped by Kaggle dataset uploads
tmp_whl = Path('/tmp/wheelhouse')
tmp_whl.mkdir(parents=True, exist_ok=True)
for w in WHEELHOUSE_DIR.glob('*.whl'):
    if 'cutlass' in w.name.lower():
        continue
    target_name = (
        w.name.replace('cu128', '+cu128')
        if ('cu128' in w.name and '+' not in w.name)
        else w.name
    )
    target = tmp_whl / target_name
    if not target.exists():
        os.symlink(w, target)

wheels = sorted(str(w) for w in tmp_whl.glob('*.whl'))
print(f'Installing {len(wheels)} wheels from {WHEELHOUSE_DIR}...')
subprocess.run(
    [sys.executable, '-m', 'pip', 'install', '-q', '--no-deps', '--force-reinstall', *wheels],
    check=True,
)
importlib.invalidate_caches()
print('Wheelhouse installation complete.')

# %%
# 2. Our agent (from the private dataset), the task list and the dev set
import json
import time
import zipfile

from swegemma.models import load_tasks

LIMIT = None     # set by scripts/kernel.py: run only the first N dev tasks
TASK_IDS = None  # set by scripts/kernel.py: explicit task IDs instead of the dev set

DATA_DIR = Path('/kaggle/input/competitions/gemma-4-developer-agent')
WORKING_DIR = Path('/kaggle/working')
# TEST runs read the dev dataset (gemma4-agent-dev); the plain gemma4-agent dataset holds the submitted build.
DS = min((Path(p) for pat in ('/kaggle/input/**/gemma4-agent-dev', '/kaggle/input/**/gemma4-agent')
          for p in glob.glob(pat, recursive=True)), key=lambda p: (not str(p).endswith('-dev'), len(p.parts)))
AGENT_DIR = WORKING_DIR / 'agent'
EXTRAS = ('BUILD_INFO.txt', 'dev_set.txt', 'dataset-metadata.json')

shutil.rmtree(AGENT_DIR, ignore_errors=True)
zips = sorted(DS.rglob('submission.zip'))
if zips:
    zipfile.ZipFile(zips[0]).extractall(AGENT_DIR)
else:  # Kaggle unpacked the zip on upload
    src = min(DS.rglob('agent.yaml'), key=lambda p: len(p.parts)).parent
    shutil.copytree(src, AGENT_DIR, ignore=shutil.ignore_patterns(*EXTRAS))

build_info = (DS / 'BUILD_INFO.txt').read_text() if (DS / 'BUILD_INFO.txt').exists() else 'no BUILD_INFO.txt\n'
(WORKING_DIR / 'BUILD_INFO.txt').write_text(build_info)
print(build_info)

TASKS_PATH = DATA_DIR / 'tasks.jsonl'
tasks = load_tasks(TASKS_PATH)
by_id = {t.instance_id: t for t in tasks}
wanted = TASK_IDS or ((DS / 'dev_set.txt').read_text().split() if (DS / 'dev_set.txt').exists() else [])
missing = [i for i in wanted if i not in by_id]
RUN_TASKS = [by_id[i] for i in wanted if i in by_id][:LIMIT]
print(f'{len(RUN_TASKS)} tasks to run: {[t.instance_id for t in RUN_TASKS]}')
assert RUN_TASKS, 'no tasks selected'
if missing:
    print('WARNING: unknown task IDs:', missing)

# %%
# 3. Start the vLLM server (as in the official notebook)
import litellm
import torch
from adk_submission import VllmConfig, VllmServer, discover_adapters
from adk_submission.discovery import discover_declared_models
from swegemma.config import ALLOWED_ADAPTER_EXTENSIONS

litellm.drop_params = True

TARGET_MODEL_NAME = 'gemma-4-31b-it-qat-w4a16-ct'
MODEL_PATH = Path('/kaggle/input/models/google/gemma-4/other/gemma-4-31b-it-qat-w4a16-ct/2')
INFERENCE_API_KEY = 'EMPTY'

# swegemma 0.2.11 (wheelhouse of 2026-10-09) replaced validate_single_declared_model
declared = discover_declared_models(AGENT_DIR)
assert len(declared) == 1, f'every agent must declare the same model; found {declared}'
declared_model = next(iter(declared))
print('declared model:', declared_model)
adapters = discover_adapters(str(AGENT_DIR), adapter_extensions=ALLOWED_ADAPTER_EXTENSIONS)

gpu_count = torch.cuda.device_count() if torch.cuda.is_available() else 1
tp_size = 4 if gpu_count >= 4 else (2 if gpu_count >= 2 else 1)
print(f'GPUs: {gpu_count} ({torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none"})')

t_server = time.time()
vllm_cfg = VllmConfig(
    model=str(MODEL_PATH),
    port=8000,
    host='127.0.0.1',
    tool_call_parser='gemma4',
    reasoning_parser='gemma4',
    max_model_len=32768,
    dtype='bfloat16' if (torch.cuda.is_available() and torch.cuda.is_bf16_supported()) else 'auto',
    gpu_memory_utilization=0.90,
    enable_auto_tool_choice=True,
    enable_lora=True,
    max_loras=8,
    max_lora_rank=128,
    tensor_parallel_size=tp_size,
    startup_timeout=60 * 20,
)
server_instance = VllmServer(vllm_cfg, adapter_manifest=adapters)
server_instance.start()
server_seconds = round(time.time() - t_server)
print(f'vLLM server started on {server_instance.base_url} (tp={tp_size}) in {server_seconds} s')

models = server_instance.create_model_registry(
    aliases=[declared_model, TARGET_MODEL_NAME],
    model_prefix='openai/',
    api_key=INFERENCE_API_KEY,
)

# %%
# 3b. Scorer-like sandbox. Adapted (modified) from Zbigniew Kirchner's notebook "Gemma 4 Agent: Run Your Agent
# Locally" (kaggle.com/code/zbigniewkirchner/gemma-4-agent-run-your-agent-locally), licensed under Apache 2.0; the
# licence text is in LICENSES/Apache-2.0.txt. Uses the "Local Eval Wheels" and "Local Eval Pythons" datasets
# published with that notebook.
# In a plain notebook the sandbox sees every Kaggle package and lacks test packages: only 52 of 129 gold patches
# pass (fastapi 10 of 67). Here every task gets a clean venv like docker/Dockerfile.sandbox (Python 3.13, pytest
# 8.4.2, competition wheels, shims, the repo on the path); gold patches pass on 127 of 129. Falls back to the plain
# sandbox if the datasets are missing.
import re
import tarfile
import tomllib

from packaging.requirements import Requirement
from packaging.version import Version
import swegemma.harness.agent_runner as agent_runner
import swegemma.harness.verification as verification
from swegemma.sandbox.subprocess import SubprocessManager

_extra = glob.glob('/kaggle/input/**/inline_snapshot-*.whl', recursive=True)
_pyds = glob.glob('/kaggle/input/**/cpython-3.13-linux.tgz.bin', recursive=True)
SCORER_LIKE = bool(_extra and _pyds)
CURRENT = {'task': None}   # the task the harness is working on
print('sandbox:', 'scorer-like' if SCORER_LIKE else 'plain notebook (Local Eval datasets not attached)')

if SCORER_LIKE:
    COMP = DATA_DIR
    EXTRA = Path(_extra[0]).parent
    PYDS = Path(_pyds[0]).parent

    def wheel_fits(wheel, tag):
        py, abi, plat = wheel.name[:-4].split('-')[-3:]
        if plat != 'any' and 'linux' not in plat:
            return False
        if abi == 'abi3':
            return int(py.split('.')[0][2:]) <= int(tag[2:])
        return any(t.startswith('py3') for t in py.split('.')) or tag in py.split('.')

    def norm(name):
        return re.sub(r'[-_.]+', '_', name).lower()

    WHEELS = {}
    for w in [*(COMP / 'wheels').glob('*.whl'), *EXTRA.glob('*.whl'), *PYDS.glob('*.whl')]:
        name, ver = w.name.split('-')[:2]
        WHEELS.setdefault(norm(name), []).append((Version(ver), w))
    OWN = {'fastapi/fastapi': 'fastapi', 'Textualize/rich': 'rich', 'psf/requests': 'requests', 'encode/httpx': 'httpx'}
    ONLY_FOR = {'pytest_httpbin': {'psf/requests'}, 'httpbin': {'psf/requests'}, 'flasgger': {'psf/requests'},
                'brotlicffi': {'psf/requests', 'encode/httpx'}, 'brotli': {'encode/httpx'},
                'zstandard': {'encode/httpx'}}
    HOST_TAG = f'cp{sys.version_info.major}{sys.version_info.minor}'
    PYTHONS = {HOST_TAG: Path(sys.executable)}

    def python_exe(tag):
        if tag not in PYTHONS:
            ver = f'{tag[2]}.{tag[3:]}'
            dest = Path(f'/tmp/py{tag}')
            if not (dest / 'python' / 'bin' / f'python{ver}').exists():
                with tarfile.open(PYDS / f'cpython-{ver}-linux.tgz.bin', 'r:gz') as t:
                    t.extractall(dest)
            PYTHONS[tag] = dest / 'python' / 'bin' / f'python{ver}'
        return PYTHONS[tag]

    IMAGE_FOLDERS = {}

    def image_folder(repo, tag):
        if (repo, tag) in IMAGE_FOLDERS:
            return IMAGE_FOLDERS[(repo, tag)]
        chosen = {}
        for name, options in WHEELS.items():
            options = [(v, w) for v, w in options if wheel_fits(w, tag)]
            if not options or name == OWN[repo] or (name in ONLY_FOR and repo not in ONLY_FOR[name]):
                continue
            from_competition = [(v, w) for v, w in options if w.parent == COMP / 'wheels']
            if name in ('pytest', 'pytest_timeout'):
                chosen[name] = next(w for v, w in options if str(v) in ('8.4.2', '2.1.0'))
            elif from_competition:
                chosen[name] = max(from_competition)[1]
            elif name != 'pygments':
                chosen[name] = max(options)[1]
        folder = Path(f'/tmp/image_{OWN[repo]}_{tag}')
        shutil.rmtree(folder, ignore_errors=True)
        subprocess.run([str(python_exe(tag)), '-m', 'pip', 'install', '-q', '--no-index', '--no-deps',
                        '--ignore-requires-python', '--target', str(folder), *map(str, chosen.values())])
        for shim in ('imp.py', 'telnetlib.py'):
            shutil.copy(COMP / 'docker' / shim, folder / shim)
        IMAGE_FOLDERS[(repo, tag)] = (folder, chosen)
        return IMAGE_FOLDERS[(repo, tag)]

    # Old public tasks need period-correct versions; the agent never sees this list.
    CALIBRATION = {
        'rich_3064': {'pygments': '2.15.1'}, 'rich_3130': {'pygments': '2.15.1'}, 'rich_3296': {'pygments': '2.16.1'},
        'rich_3469': {'pygments': '2.18.0'}, 'rich_3782': {'pygments': '2.19.2'}, 'rich_4070': {'pygments': '2.19.2'},
        'rich_4079': {'pygments': '2.20.0'},
        'requests_6589': {'werkzeug': '2.3.8', 'flask': '2.3.3'}, 'requests_6592': {'werkzeug': '2.3.8', 'flask': '2.3.3'},
        'requests_6629': {'werkzeug': '2.3.8', 'flask': '2.3.3'},
    }
    TASK_PYTHON = {'requests_6757': 'cp312', 'rich_3472': 'cp312'}
    ASYNC_TESTS = {'fastapi_15745', 'fastapi_15763', 'fastapi_15785'}
    NO_CERT_TIME = {'requests_6757'}

    SHIMS = Path('/tmp/shims')
    (SHIMS / 'swe_async_shim-0.1.dist-info').mkdir(parents=True, exist_ok=True)
    (SHIMS / 'swe_async_shim-0.1.dist-info' / 'METADATA').write_text(
        'Metadata-Version: 2.1\nName: swe-async-shim\nVersion: 0.1\n')
    (SHIMS / 'swe_async_shim-0.1.dist-info' / 'entry_points.txt').write_text(
        '[pytest11]\nswe_async_shim = swe_async_shim\n')
    (SHIMS / 'swe_async_shim.py').write_text(
        'import asyncio, inspect\nimport pytest\n\n\n'
        '@pytest.hookimpl(tryfirst=True)\ndef pytest_pyfunc_call(pyfuncitem):\n'
        '    if inspect.iscoroutinefunction(pyfuncitem.obj):\n'
        '        asyncio.run(pyfuncitem.obj(**{a: pyfuncitem.funcargs[a] for a in pyfuncitem._fixtureinfo.argnames}))\n'
        '        return True\n')
    (SHIMS / 'swe_no_cert_time.py').write_text(
        'import ssl\n_new = ssl.SSLContext.__new__\n\n\n'
        'def _new_no_time(cls, *args, **kwargs):\n    ctx = _new(cls, *args, **kwargs)\n'
        '    ctx.verify_flags |= 0x200000\n    return ctx\n\n\n'
        'ssl.SSLContext.__new__ = staticmethod(_new_no_time)\n')

    def poetry_to_pep440(spec):
        spec = spec if isinstance(spec, str) else spec.get('version', '')
        m = re.fullmatch(r'\^(\d+)(\.\d+)?(\.\d+)?', spec.strip())
        return f'>={spec.strip()[1:]},<{int(m.group(1)) + 1}' if m else ('' if spec.strip() == '*' else spec)

    def snapshot_versions(workspace, repo, tag, chosen):
        """Newest wheel the snapshot's pyproject.toml allows, plus what that wheel requires."""
        try:
            data = tomllib.loads(Path(workspace, 'pyproject.toml').read_text())
        except Exception:
            data = {}
        queue = list(data.get('project', {}).get('dependencies', []))
        queue += [n + poetry_to_pep440(s) for n, s in data.get('tool', {}).get('poetry', {}).get('dependencies', {}).items()
                  if n != 'python']
        picks, seen = {}, set()
        while queue:
            try:
                req = Requirement(queue.pop(0))
            except Exception:
                continue
            key = norm(req.name)
            if key in seen or key == OWN.get(repo) or (req.marker and not req.marker.evaluate({'extra': ''})):
                continue
            seen.add(key)
            options = [(v, w) for v, w in WHEELS.get(key, []) if wheel_fits(w, tag)
                       and req.specifier.contains(v, prereleases=True)
                       and not (key in ONLY_FOR and repo not in ONLY_FOR[key])]
            if options:
                best = max(options)[1]
                if best != chosen.get(key):
                    picks[key] = best
                with zipfile.ZipFile(best) as z:
                    meta = next(n for n in z.namelist() if n.endswith('.dist-info/METADATA'))
                    queue += [l.split(':', 1)[1].strip() for l in z.read(meta).decode().splitlines()
                              if l.startswith('Requires-Dist:')]
        return picks

    def setup_sandbox(docker, sandbox_id, repo='', **kwargs):
        """Replaces the harness function that does nothing in a notebook; runs for the agent and the grading sandbox."""
        task = CURRENT['task']
        tag = TASK_PYTHON.get(task, 'cp313')
        site = Path(docker.exec(sandbox_id, 'python -c "import site; print(site.getsitepackages()[0])"').stdout.strip())
        if tag != HOST_TAG:   # rebuild the sandbox venv on the Python the task needs
            venv = site.parents[2]
            subprocess.run([str(python_exe(tag)), '-m', 'venv', '--clear', '--without-pip', str(venv)], check=True)
            site = next(venv.glob('lib/python3*/site-packages'))
        workspace = docker.exec(sandbox_id, 'pwd').stdout.strip()
        folder, chosen = image_folder(repo, tag)
        (site / '00_src.pth').write_text(f'{workspace}/src\n')
        (site / '01_image.pth').write_text(f'{folder}\n')
        (site / 'zz_workspace_paths.pth').write_text('\n'.join(
            str(p) for p in Path(workspace).iterdir() if p.is_dir() and not p.name.startswith('.')) + '\n')
        if task in ASYNC_TESTS:
            (site / '02_async.pth').write_text(f'{SHIMS}\n')
        if task in NO_CERT_TIME:
            (site / '03_no_cert_time.pth').write_text(
                f'import sys; sys.path.insert(0, {str(SHIMS)!r}); import swe_no_cert_time\n')
        picks = snapshot_versions(workspace, repo, tag, chosen)
        for name, ver in CALIBRATION.get(task, {}).items():
            picks[name] = next(w for v, w in WHEELS[name] if str(v) == ver and wheel_fits(w, tag))
        if picks:   # the clean venv has no pip, so install into it from here
            subprocess.run([str(python_exe(tag)), '-m', 'pip', 'install', '-q', '--no-index', '--no-deps', '--upgrade',
                            '--ignore-requires-python', '--target', str(site), *map(str, picks.values())])

    verification.install_test_dependencies = setup_sandbox   # grading sandbox
    agent_runner.install_test_dependencies = setup_sandbox   # agent sandbox
    print(len(WHEELS), 'packages available; scorer-like sandbox ready')

# %%
# 4. Run each task: Phase 1 (agent patch) and Phase 2 (hidden-test verification)
import asyncio
import concurrent.futures

import yaml
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps._configs import EventsCompactionConfig
from swegemma.config import EvalConfig, build_submission_limits
from swegemma.evaluate import Evaluator


def run_sync(coro_or_fn, *args, **kwargs):
    """Run an async coroutine synchronously inside a notebook event loop."""
    fn = (lambda: coro_or_fn(*args, **kwargs)) if callable(coro_or_fn) else (lambda: coro_or_fn)
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop is not None and loop.is_running():
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(lambda: asyncio.run(fn())).result()
    return asyncio.run(fn())


ev = yaml.safe_load((AGENT_DIR / 'eval_config.yaml').read_text(encoding='utf-8'))
ev = ev.get('evaluation', ev)
turns_raw = ev.get('max_turns', ev.get('max_llm_calls'))
limits, gen_constraints = build_submission_limits()

eval_config = EvalConfig(
    tasks_path=TASKS_PATH,
    snapshots_dir=DATA_DIR / 'snapshots',
    results_dir=WORKING_DIR / 'results',
    submission_dir=AGENT_DIR,
    models=models,
    sandbox='subprocess',
    timeout_seconds=int(ev.get('timeout_seconds', 300)),
    max_time_minutes=float(ev.get('max_time_minutes', 60.0)),
    max_tool_calls=int(ev.get('max_tool_calls', 100)),
    max_turns=int(turns_raw) if turns_raw is not None else None,
    limits=limits,
    generation_constraints=gen_constraints,
    adapter_manifest=adapters,
    context_cache_config=ContextCacheConfig(min_tokens=2048, ttl_seconds=1800, cache_intervals=10),
    # Same compaction settings as the scoring run (HARNESS_README section 7.2)
    events_compaction_config=EventsCompactionConfig(
        compaction_interval=5,
        overlap_size=2,
        token_threshold=14336,
        event_retention_size=5,
    ),
    graph_dir=str(DATA_DIR / 'graphs'),
    embeddings_dir=str(DATA_DIR / 'embeddings'),
    wheels_dir=DATA_DIR / 'wheels',
    verbose=False,
)
evaluator = Evaluator(eval_config)
if SCORER_LIKE:   # no Kaggle packages in the sandbox
    evaluator.sandbox = evaluator.docker = SubprocessManager(timeout_seconds=int(ev.get('timeout_seconds', 300)),
                                                             system_site_packages=False)

FIELDS = ('resolved', 'test_exit_code', 'tool_calls', 'duration_seconds', 'error', 'agent_error')
rows = []
summary_path = WORKING_DIR / 'run_tasks.jsonl'
summary_path.write_text('')
for idx, task in enumerate(RUN_TASKS, start=1):
    print(f'[{idx}/{len(RUN_TASKS)}] {task.instance_id} ({task.repo})', flush=True)
    t0 = time.time()
    row = {'id': task.instance_id, 'repo': task.repo}
    CURRENT['task'] = task.instance_id
    try:
        result = run_sync(evaluator.evaluate_task, task=task, task_index=idx, total_tasks=len(RUN_TASKS))
        row.update({k: getattr(result, k) for k in FIELDS if hasattr(result, k)})
        patch = getattr(result, 'agent_patch', '') or ''
        row['patch_chars'] = len(patch)
        for sub, text in (('patches', patch), ('test_outputs', getattr(result, 'test_output', '') or '')):
            (WORKING_DIR / 'results' / sub).mkdir(parents=True, exist_ok=True)
            ext = 'patch' if sub == 'patches' else 'log'
            (WORKING_DIR / 'results' / sub / f'{task.instance_id}.{ext}').write_text(text)
    except Exception as e:  # keep going; one broken task shouldn't end the run
        row['exception'] = repr(e)[:2000]
    row['wall_seconds'] = round(time.time() - t0, 1)
    rows.append(row)
    with summary_path.open('a') as f:
        f.write(json.dumps(row, default=str) + '\n')
    print('   ', row, flush=True)

# %%
# 5. Summary
resolved = sum(r.get('resolved') is True for r in rows)
agent_min = [r['duration_seconds'] / 60 for r in rows if isinstance(r.get('duration_seconds'), (int, float))]
summary = {
    'build': build_info.splitlines()[0],
    'tasks': len(rows),
    'resolved': resolved,
    'resolve_rate': round(resolved / len(rows), 3),
    'avg_agent_minutes': round(sum(agent_min) / len(agent_min), 2) if agent_min else None,
    'avg_wall_minutes_per_task': round(sum(r['wall_seconds'] for r in rows) / len(rows) / 60, 2),
    'vllm_startup_seconds': server_seconds,
    'sandbox': 'scorer-like' if SCORER_LIKE else 'plain',
    'gpus': gpu_count,
}
(WORKING_DIR / 'run_summary.json').write_text(json.dumps(summary, indent=2))
print(json.dumps(summary, indent=2))
server_instance.stop() if hasattr(server_instance, 'stop') else None
