# Harness notes

How submissions are run and scored, condensed from `data/HARNESS_README.md` (the authoritative source, downloaded by `scripts/fetch_data.sh`) and the competition pages. Section numbers like (§5.3) point into that README.

## Scoring

| Item | Value |
|---|---|
| Metric | Resolution rate: resolved tasks ÷ tasks in the split. |
| Resolved means | Hidden-test pytest exits 0, and the JUnit report shows every required test (`FAIL_TO_PASS`, `PASS_TO_PASS`) passed, none skipped, no failures or errors (§8.2). |
| Hidden test set | About 120 tasks; the public leaderboard uses 58 of them, the private one the rest. |
| Time limit | 12 hours to submit patches for all tasks, sandbox setup included, patch validation excluded. Going over errors the submission. Most tasks end before their limit: a public notebook scores with 8 min/task. |
| Submissions | 1 per day (resets 00:00 UTC); one pending at a time. Scoring queue was about 33 h in October 2026. |
| Deadlines | Entry and team merge Nov 25, 2026; final submission Dec 2, 2026. |

## Competition data

| Path | What it is | Size |
|---|---|---|
| `HARNESS_README.md` | Full harness reference. | 49 KB |
| `tasks.jsonl` | 129 published tasks: FastAPI 67, Rich 48, Requests 13, HTTPX 1. Fields: `instance_id`, `repo`, `base_commit`, `problem_statement`, `hints_text`, `created_at`, plus the gold `patch` and hidden `test_patch`. None has hints. | 2 MB |
| `sample_submission/` | Starter agent. Its two LoRA adapters are random placeholders. | 450 KB |
| `snapshots/` | Repo snapshot per task (`.tgz`). | ~22 GB |
| `graphs/`, `embeddings/` | Code graph and symbol embeddings per repo commit, used by the code-intelligence tools. | ~1 GB |
| `wheels/`, `docker/`, `sandbox/` | Offline packages and sandbox setup. | small |

Only the first three are downloaded to the Mac. Everything else is used on Kaggle.

## Submission format (§2)

- Exactly one root config: `agent.yaml`, `agent.yml`, `root_agent.yaml` or `root_agent.yml`.
- Allowed file types: `.yaml .yml .md .txt .py .json .safetensors`. Anything else (including `.sh`, `.bin`) is rejected.
- Total unpacked size under 3 GiB. No symlinks.
- `!include <path>` embeds a file. The path is relative to the file containing it; `.md`/`.txt` load as text, `.yaml` is parsed. Absolute paths and paths escaping the submission are blocked.
- Every agent must use the same model: `gemma-4-31b-it-qat-w4a16-ct`, or (since Oct 11, 2026) one of the smaller `gemma-4-12b-it-qat-w4a16-ct`, `gemma-4-e4b-it-qat-w4a16-ct`, `gemma-4-e2b-it-qat-w4a16-ct`. Agents may attach different LoRA adapters. Serving the 12B needs extra vLLM arguments (staff post, discussion 748287).
- `eval_config.yaml` holds budgets under `evaluation:`. **Without it, each task gets 60 minutes and 100 tool calls**, which would blow the 12-hour limit.

The official sample, for reference:

```yaml
name: swe_baseline_agent
model: gemma-4-31b-it-qat-w4a16-ct
adapter: main_lora                       # placeholder weights; we remove this line
instruction: !include prompts/system.md
tools:
  - run_command
  - read_file
  - edit_file
  - write_file
  - get_status
  - submit_patch
  - get_code_neighbors
  - search_similar_code
  - get_code_subgraph
  - agent_tool:                          # a helper agent the main agent can call like a tool
      config_path: sub_agents/code_analyzer.yaml
      skip_summarization: true
generate_content_config: !include configs/sampling.yaml
```

### Agent fields (`LlmAgent`, the default class)

| Field | Notes |
|---|---|
| `name`, `model` | Required. |
| `instruction` | The system prompt. ADK fills `{name}` from session state (see below). |
| `description` | What a parent agent sees when deciding to delegate. |
| `tools` | Tool names, `agent_tool: {config_path, skip_summarization}` entries, or inline agents. |
| `sub_agents` | `{config_path}` entries for agent transfer. |
| `skills` | Paths to skill folders, each with a `SKILL.md`. |
| `adapter` | Name of a folder under `adapters/` holding a PEFT LoRA (`adapter_config.json` + `adapter_model.safetensors`). |
| `output_key`, `include_contents`, `disallow_transfer_*` | Advanced flow control. |
| `generate_content_config` | Sampling settings (below). |

Other classes: `SequentialAgent`, `ParallelAgent` and `LoopAgent` (up to 500 iterations) run their `sub_agents` in fixed patterns.

### Sampling settings (`generate_content_config`)

| Setting | Allowed | Sample |
|---|---|---|
| `temperature`, `top_p`, `top_k`, penalties, `seed`, `stop_sequences` | Any valid value | `temperature: 0.2`, `top_p: 0.95` |
| `max_output_tokens` | 1 to 32,768 (default 16,384) | 16,384 |
| `thinking_config.thinking_budget` | 0 to 32,768 (default 4,096); 0 disables thinking | 4,096 |
| `thinking_config.include_thoughts` | true / false | true |
| `thinking_config.thinking_level` | Avoid with vLLM; use `thinking_budget` instead | not set |
| `tools`, `system_instruction`, `http_options`, `safety_settings`, `response_schema` | **Forbidden** (validation error) | |

### Braces in prompts can crash the agent

ADK replaces `{name}` in an instruction with the session-state value `name`. The harness sets `problem_description` always and `hints` only when the task has hints. Any other `{identifier}` in a prompt, such as a code example with `{value}`, raises an error at runtime. Write `{hints?}` for optional values and avoid other braces around plain words. `scripts/pack.py` checks this.

## What the agent sees (§5)

The first user message has up to seven parts: the repo name and problem statement; hints; the task budget; environment rules (command timeout, 5,000-character output limit, 150 lines per `read_file`, offline); standard instructions (work in `/workspace`, verify with targeted tests, call `submit_patch`); a note on the code-intelligence tools; and the first 150 entries of `find . -maxdepth 3`.

### How a task ends (§5.3)

| Event | Effect |
|---|---|
| `submit_patch` called | The loop ends as soon as the current turn finishes. Verify first, submit last. |
| Turn ends without a tool call | The harness sends a nudge. After 3 consecutive nudges the task ends. |
| Output cut off mid tool call | Nudge: "emit your next tool call immediately… split the change into smaller edits". |
| Budget exhausted | Task ends; the current diff is still extracted and graded. |
| 10 or fewer tool calls left (when the budget is at least 20) | Every tool response carries a `budget_warning`. |

## Tools (§6)

All return JSON with `"status": "ok"` or `"status": "error"` plus details.

| Tool | Counts as a call | Behaviour |
|---|---|---|
| `run_command(command)` | yes | Bash in `/workspace`. Timeout is `timeout_seconds` or the time left, whichever is less; a timeout doesn't end the task. stdout and stderr each cut to 5,000 characters. |
| `read_file(filepath, start_line, end_line)` | yes | 1-indexed, inclusive. At most 150 lines and 10,000 characters per call; `is_truncated` tells you if there's more. |
| `edit_file(filepath, old_string, new_string, allow_multiple=False)` | yes | Replace text. Matching tries exact, then line-by-line ignoring indentation, then a whitespace-tolerant regex. Fails if `old_string` matches more than once (unless `allow_multiple`), or the file is missing or empty. |
| `write_file(filepath, content)` | yes | Create or overwrite; makes parent folders. |
| `get_code_neighbors(node, edge_type, max_neighbors=50)` | yes | Callers, callees and definitions of a symbol. Short names like `FastAPI.get` are resolved. |
| `search_similar_code(query, k=10)` | yes | Nearest symbols by embedding. **The query must be a symbol name** (`HTTPConnection`), not a sentence or error message: there is no live embedding model. |
| `get_code_subgraph(nodes)` | yes | The graph connecting a list of symbols. |
| `get_status()` | no | Budget used and left. |
| `submit_patch()` | no | Records `git diff` of `/workspace` (new files included) and ends the task after this turn. |

Paths are relative to `/workspace`; `..` is rejected.

## Budgets and limits (§7)

| Setting | `eval_config.yaml` key | Harness default | Sample | Ours (start) |
|---|---|---|---|---|
| Agent time per task | `max_time_minutes` | 60 | 1 | 4 |
| Tool calls per task | `max_tool_calls` | 100 | 10 | 40 |
| Model turns per task | `max_turns` | 500 | 50 | 60 |
| Command timeout | `timeout_seconds` | 300 s | 60 s | 180 s |

The task timer starts only after the sandbox is set up, so setup time is outside `max_time_minutes`. It still counts toward the 12-hour limit.

| Context setting | Scoring value |
|---|---|
| `max_model_len` | 32,768 tokens (prompt + thinking + output) |
| Compaction | Every 5 events once history passes 14,336 tokens; keeps the last 5, overlap 2 |
| Generation speed | About 25 tokens per second |

The official Getting Started notebook uses a compaction interval of 15; our TEST notebook uses 5 to match scoring.

## Sandbox and grading (§4, §8)

| Step | Detail |
|---|---|
| Container A setup | Extract the snapshot at `base_commit` (no future git history), `pip install -e`, install test dependencies, write `pytest.ini` and `conftest.py`, commit "baseline". |
| Container limits | 4 GiB RAM (over it: killed, exit 137), 2 vCPUs, no network. Kaggle notebooks use a subprocess sandbox instead of Docker. |
| Patch | `git add -N . && git diff` of `/workspace`. Untracked files in `/workspace` are included, so scratch scripts belong in `/tmp`. |
| Container B | Fresh snapshot, apply the patch (four increasingly lenient methods), reset test and config files, apply the hidden `test_patch`, run pytest on the target tests. |
| Reset before grading | `test_*.py`, `*_test.py`, `.py` files under `tests/`, `test/`, `testing/`, plus `conftest.py`, `pytest.ini`, `pyproject.toml`, `tox.ini`, `setup.cfg`, `sitecustomize.py`, `*.pth`. Changes there are thrown away. |

## Measured in our TEST runs

| Finding | Value or effect | Source |
|---|---|---|
| vLLM startup on 4× L4 | 433 s | smoke test, 2026-10-11 |
| Generation speed | About 37 tokens/s for a single long reply (a 3,971-token think took about 108 s) | rich_3506 trace |
| Patch extraction | Edits to test and config files are left out of the patch: `tox.ini` edits gave `patch_size 0` (requests_6757, Oct 11 and Oct 26), and a new `test_deprecation.py` was not counted (fastapi_14964). After a crash or timeout the harness still extracts the diff (rich_3506, Oct 26: 1,924 chars). New untracked files, such as scratch scripts, are included. | Oct 11 and Oct 26 traces |
| `submit_patch` does not end the run | The run ends only when the model stops calling tools; each `submit_patch` replaces the previous patch. requests_6757 submitted 7 times, and a 325-char patch was replaced by later empty ones. | requests_6757, Oct 26 |
| Context overflow | `max_output_tokens: 16384` leaves 16,384 tokens for the prompt. rich_3506 crashed with `ContextWindowExceededError` once its prompt passed that, compaction at 14,336 notwithstanding. | rich_3506, Oct 26 |
| `pip install` | Hangs until `timeout_seconds` (offline sandbox) | requests_6757 |
| Budget warnings | Near the tool-call limit, tool results carry `"budget_warning": "Only N calls left"`, so the agent is told about calls but not about time | fastapi_13713, Nov 24 |
| Malformed `edit_file` loop | The model can put `old_string` inside the `new_string` value (`...`,old_string:`), get a missing-parameter error, and repeat the identical call: 19 times in a row in fastapi_14463 until the time ran out | fastapi_14463, Nov 24 |
| Kaggle notebook sandbox | Differs from the real grader in ways that fail correct fixes. It lacks `inline_snapshot` (FastAPI tutorial tests) and `dirty_equals`. `requests` tests import an installed copy, not `/workspace/src`, so the patch has no effect: a gold-identical fix failed, and the agent's own checks only saw its edit with `PYTHONPATH=/workspace/src`. rich's Pygments-dependent syntax tests (`test_from_path`, `test_syntax_guess_lexer`) failed in two unrelated tasks. So TEST runs undercount: b3edbc69 had 2 gold-identical fixes marked failed. Zbigniew Kirchner measured it on all public tasks: only 52 of 129 gold patches pass in a plain notebook (fastapi 10 of 67), 127 of 129 in his scorer-like sandbox, which `notebooks/test_notebook.py` cell 3b now uses (from Nov 24). Runs before and after the switch are not comparable. | fastapi_14964, fastapi_13713, requests_7315, rich_3296, rich_4070 (Oct 26); discussion 751487 |
| Thinking stays in the history | A step's thinking is re-sent in every later step: after the 3,971-token think (prompt 5,074), the next prompt was 9,089 = 5,074 + 3,971 + the small tool result. So thinking costs decode time once and context space on every later step, and brings compaction closer. | rich_3506 trace |

## Gotchas

- The sample prompt tells the agent to call `search_similar_code` with error-message keywords. That contradicts how the tool works.
- Huge `edit_file` calls after long thinking get cut off by `max_output_tokens`. Prefer small, incremental edits.
- Don't touch `/workspace/pytest.ini` or `conftest.py`; they're part of the baseline commit, so edits show up in the patch.
- Editing `pyproject.toml` or `setup.cfg` does nothing; they are reset before grading.
- An empty patch can't pass. The sample prompt insists on a non-empty patch.

## Kaggle environment

| Item | Value |
|---|---|
| Competition files | `/kaggle/input/competitions/gemma-4-developer-agent` |
| Our dataset | `/kaggle/input/datasets/while404/gemma4-agent` |
| Model weights | `/kaggle/input/models/google/gemma-4/other/gemma-4-31b-it-qat-w4a16-ct/2` |
| Harness packages | Dataset `metric/gemma-4-developer-agent-wheelhouse` |
| GPU notebooks | Machine shape `NvidiaL4`, internet off. GPU quota is used at 2× the normal rate. vLLM takes several minutes to start. |
