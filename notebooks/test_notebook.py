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
DS = min((Path(p) for p in glob.glob('/kaggle/input/**/gemma4-agent', recursive=True)), key=lambda p: len(p.parts))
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

FIELDS = ('resolved', 'test_exit_code', 'tool_calls', 'duration_seconds', 'error', 'agent_error')
rows = []
summary_path = WORKING_DIR / 'run_tasks.jsonl'
summary_path.write_text('')
for idx, task in enumerate(RUN_TASKS, start=1):
    print(f'[{idx}/{len(RUN_TASKS)}] {task.instance_id} ({task.repo})', flush=True)
    t0 = time.time()
    row = {'id': task.instance_id, 'repo': task.repo}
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
    'gpus': gpu_count,
}
(WORKING_DIR / 'run_summary.json').write_text(json.dumps(summary, indent=2))
print(json.dumps(summary, indent=2))
server_instance.stop() if hasattr(server_instance, 'stop') else None
