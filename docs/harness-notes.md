# Harness notes

Facts about how submissions are run and scored. The authoritative source is `data/HARNESS_README.md` (downloaded by `scripts/fetch_data.sh`) plus the competition's Overview, Data and Rules pages. When they disagree with this file, they win; update this file.

## Scoring and limits

| Item | Value |
|---|---|
| Metric | Resolve rate: share of tasks whose hidden tests pass. |
| Hidden test set | About 120 tasks, split roughly half and half between the public leaderboard (58 tasks) and the private one. |
| Scorer hardware | 4× NVIDIA L4. Tasks run one after another. |
| Total time limit | 12 hours, **including sandbox setup**. Going over errors the whole submission. |
| Submissions | 1 per day; the count resets at 00:00 UTC. Errored submissions still count. |
| Deadlines | Entry and team merge: Nov 25, 2026. Final submission: Dec 2, 2026. Check the exact times on the Overview page. |

## Submission format

| Part | Required | Notes |
|---|---|---|
| `agent.yaml` at the zip root | yes | Google ADK Agent Config YAML. Declarative only: no Python agent code. |
| Model | fixed | `gemma-4-31b-it-qat-w4a16-ct`. Optional LoRA adapters via an `adapter:` line. |
| `eval_config.yaml` | no | Budgets, under an `evaluation:` key. |
| `prompts/` | no | Prompt files referenced from the YAML. |
| `configs/sampling.yaml` | no | Sampling settings. |
| `sub_agents/` | no | YAML configs for helper agents. |
| `skills/` | no | Skill folders (`SKILL.md` plus resources and scripts). |

Budgets in the official sample are far too small for real tasks:

| Setting | Sample | Ours (start) |
|---|---|---|
| `timeout_seconds` (per tool call) | 60 | 180 |
| `max_tool_calls` | 10 | 40 |
| `max_time_minutes` (per task) | 1 | 4 |
| `max_turns` | 50 | 60 |

## Sandbox

| Container | Role |
|---|---|
| A | Runs the agent. The repo is at `/workspace`. |
| B | Applies the agent's diff plus the hidden `test_patch` to a clean copy and runs pytest. |

Rules that follow from this:

- Everything changed under `/workspace` ends up in the diff. Scratch and reproduction scripts go in `/tmp`.
- Edits to test files and config files are reset before grading, so "fixing" a test does nothing.
- Never modify `/workspace/pytest.ini` or `conftest.py`.
- If the agent never calls `submit_patch`, the harness extracts the diff anyway. `submit_patch` is mostly a clean way to finish early.

## Tools

| Tool | Counts toward `max_tool_calls` | Notes |
|---|---|---|
| `run_command` | yes | Shell in Container A, limited by `timeout_seconds`. |
| `read_file` | yes | At most 150 lines or 10,000 characters per call. Use line ranges. |
| `edit_file` | yes | Search and replace with three tiers of matching, strict first. |
| `write_file` | yes | Creates or overwrites a file. |
| `get_code_neighbors` | yes | Code-graph navigation around a symbol. |
| `get_code_subgraph` | yes | A larger slice of the code graph. |
| `search_similar_code` | yes | Takes **symbol names**, not free text or error messages. |
| `get_status` | no (free) | Remaining budget. |
| `submit_patch` | no (free) | Ends the task. |
| `run_skill_script`, `load_skill_resource` | yes | Available when skills are included. |

Known mistake in the official sample: `prompts/system.md` tells the agent to call `search_similar_code` with keywords from the error message. That doesn't match how the tool works.

## Model and context

| Setting | Value |
|---|---|
| `max_model_len` (context window) | 32,768 tokens |
| Compaction | Starts when history passes 14,336 tokens; interval 5 |
| Default `max_output_tokens` | 16,384 |
| Default `thinking_budget` | 4,096 |
| Generation speed on the scorer | About 25 tokens per second |

## Common failure modes

- Malformed tool calls, or calls to tools that aren't declared in `agent.yaml`.
- Reading whole files and flooding the context, then losing findings at compaction.
- Running the full test suite and hitting `timeout_seconds`.
- Spending the time budget on thinking instead of acting.

## Kaggle environment

| Item | Value |
|---|---|
| Competition type | Code competition: Kaggle reruns your notebook and takes `/kaggle/working/submission.zip` from its output. |
| Competition files | `/kaggle/input/competitions/gemma-4-developer-agent` |
| Your datasets | `/kaggle/input/datasets/<owner>/<slug>` |
| Model weights | `/kaggle/input/models/google/gemma-4/other/gemma-4-31b-it-qat-w4a16-ct/2` |
| Offline Python packages | Dataset `metric/gemma-4-developer-agent-wheelhouse` |
| L4×4 notebooks | Internet must be off. GPU quota is used at 2× the normal rate. Queues can be long. |
