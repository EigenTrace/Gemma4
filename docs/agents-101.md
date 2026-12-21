# Agents 101, for this competition

Background notes on how coding agents work, as they apply to this competition.

The model is fixed, so this competition is not about training. It is about designing how the model works: what it is told, which tools it gets, how long it may think and how long it may run. That is agent engineering, the same kind of work that goes into coding assistants, support bots and internal copilots.

## 1. What an agent is

A language model on its own turns text into more text. An agent puts the model in a loop where its output can do things:

| Step | Who | What happens |
|---|---|---|
| 1 | Harness | Sends the model the system prompt (your rules), the tools it may call, and a first message with the task (a GitHub issue), the budget, the sandbox rules and a listing of the repo. |
| 2 | Model | Replies with plain text or a **tool call**, for example `run_command(command="pytest tests/test_x.py -q")`. |
| 3 | Harness | Runs the tool inside the sandbox (Container A) and appends the result to the conversation. |
| 4 | Model | Reads the result and picks the next call. Steps 2 to 4 repeat. |
| 5 | Harness | Stops after the turn in which the model calls `submit_patch`, when a budget runs out (turns, tool calls, minutes), or after 3 turns in a row without a tool call. |
| 6 | Grader | Takes the diff of `/workspace`, applies it in a clean Container B along with hidden tests, and runs pytest. If they pass, the task is resolved. |

This reason, act, observe loop is called **ReAct**. Claude Code, Cursor's agent, OpenHands and SWE-agent are all variations of it.

The score is the resolve rate:

$$\text{score} = \frac{\text{tasks whose hidden tests pass}}{\text{total tasks}}$$

There is no partial credit. A patch that fixes most of an issue scores the same as no patch.

## 2. What a tool call is

The model doesn't run anything itself. It writes a structured request, and the harness runs it. Each tool has a name, a description and a parameter schema, and all of them are placed in the model's context so it knows what exists.

When the model writes something that isn't a valid call (a misspelled tool, a missing argument, broken JSON), the turn is wasted. A 31B model quantized to 4 bits does this more often than frontier models, and it is one of the main failure modes to look for in transcripts. Two consequences:

- A few clear tools beat many tools. Every tool listed costs context and adds a way to go wrong.
- The prompt should teach the right argument shapes. For example, `search_similar_code` wants a symbol name such as `parse_header`, not a sentence or an error message.

## 3. The context window is the agent's whole memory

Everything the model knows during a task has to fit in its context window, which is 32,768 tokens here. A token is roughly three quarters of an English word, or 3 to 4 characters of code.

| What sits in context | Rough size (tokens) |
|---|---|
| System prompt and tool schemas | 2,000 to 4,000 |
| Issue text | 300 to 2,000 |
| Each tool result (a file read, test output) | 500 to 3,000 |
| The model's own thinking and replies | up to `thinking_budget` + `max_output_tokens` per turn |

Once the history passes 14,336 tokens, the harness **compacts** it: older turns are summarised and details are lost. An agent that dumps whole files or full test logs forgets its own findings sooner. Habits like grepping before reading, reading line ranges, running one test instead of the whole suite and piping long output through `tail -30` raise the score directly.

## 4. Thinking costs time

Gemma 4 can think (write hidden reasoning) before each reply, and `thinking_budget` caps how much per turn. Thinking helps on hard steps, but the scorer generates about 25 tokens per second:

$$\text{seconds per turn} \approx \frac{\text{thinking tokens} + \text{output tokens}}{25}$$

A full 4,096-token think takes about 160 seconds, which is most of a 4-minute task budget.

The per-task limit counts only the agent's own time. The whole run, sandbox setup included, must also finish within 12 hours, or the entire submission errors:

$$N_\text{tasks} \times \left(t_\text{task} + t_\text{setup}\right) < 720 \text{ minutes}$$

With about 120 tasks, a 4-minute task limit and roughly 1 minute of setup (a guess until we measure it) come to 600 minutes, leaving 2 hours of margin. The budget in `eval_config.yaml` is a safety rail first and a tuning knob second.

## 5. The levers you control

The submission is configuration, not code. These are all the knobs:

| Lever | File | What it changes |
|---|---|---|
| System prompt | `prompts/system.md` | The agent's workflow and rules. By far the biggest lever. |
| Tool list | `agent.yaml`, under `tools:` | Which of the 9 built-in tools the model can call. |
| Sampling | `configs/sampling.yaml` | `temperature`, `top_p`, `max_output_tokens`, `thinking_budget`. |
| Budgets | `eval_config.yaml` | `max_turns`, `max_tool_calls`, `max_time_minutes`, per-call `timeout_seconds`. |
| Helper agents | `sub_agents/*.yaml`, attached as an `agent_tool` | A helper with its own fresh context (for example, "find where X is implemented") that the main agent calls like a tool, so file dumps stay out of the main context. |
| Skills | `skills/<name>/SKILL.md`, listed under `skills:` | Reusable procedures and scripts that the agent loads only when it needs them. |
| LoRA adapters | `adapters/<name>/`, selected with `adapter: <name>` | Fine-tuned weights on top of Gemma. Needs GPU training; leave it for last, if at all. |

Temperature controls randomness. At 0 the model always picks its most likely next token: repeatable, but it can get stuck repeating itself. Values around 0.6 to 1.0 add variety. For tool-heavy agents, lower temperature usually means fewer malformed calls.

## 6. What a good coding agent does

Published SWE-bench agents converge on roughly the same playbook:

| Phase | What the agent does | Tools |
|---|---|---|
| Understand | Restate the bug: expected behaviour versus actual behaviour. | none |
| Locate | Grep for names from the issue; read only the relevant functions. | `run_command` (`grep -rn`), `read_file`, `get_code_neighbors` |
| Reproduce | Write a tiny script in `/tmp` that shows the bug. | `write_file`, `run_command` |
| Fix | Make the smallest edit that fixes the root cause. | `edit_file` |
| Verify | Rerun the reproduction and the nearest existing tests. | `run_command` |
| Submit | Call `submit_patch`. | `submit_patch` |

Agentless (2024) showed that even a fixed pipeline with no free-form loop is competitive. Structure in the prompt tends to matter more than cleverness in the agent.

## 7. How to improve an agent

1. Run it on a fixed dev set.
2. Read the transcripts of the failures. This is where the insight is.
3. Sort failures into buckets: malformed tool call, never found the right file, wrong fix, ran out of time, lost track after compaction, broke other tests.
4. Fix the biggest bucket with the smallest change, usually in the prompt or the budget.
5. Rerun the same dev set, compare, and log it in `experiments/log.md`.

Eval, error analysis, targeted fix: the loop only works if the experiment log is honest about what each run changed and what it scored.

## 8. Glossary

| Term | Meaning |
|---|---|
| Harness | The program that runs the loop, executes tools and enforces budgets. Here it is swegemma on top of Google's ADK. |
| ADK | Google's Agent Development Kit. The submission uses its YAML Agent Config format. |
| Patch, diff | The text of the changes the agent made to the repo. This is what gets graded. |
| Hidden tests | Tests the grader adds after the agent finishes (the `test_patch`). The agent never sees them. |
| QAT w4a16 | Weights stored in 4 bits (trained with quantization in mind), activations in 16 bits. Smaller and faster, slightly weaker. |
| LoRA | Low-rank adapters: a small set of extra weights that fine-tune a model cheaply. |
| Compaction | Summarising old turns to free up context. |
| Resolve rate | The share of tasks whose hidden tests pass. |

## 9. Further reading, in this order

1. [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents) (Anthropic): when to use agents versus fixed workflows.
2. [ReAct](https://arxiv.org/abs/2210.03629): the reason, act, observe loop.
3. [SWE-bench](https://www.swebench.com/): the benchmark this competition is modelled on.
4. [SWE-agent](https://arxiv.org/abs/2405.15793): why tool design ("agent-computer interfaces") matters.
5. [Agentless](https://arxiv.org/abs/2407.01489): the simple pipeline baseline.
6. [ADK Agent Config](https://adk.dev/agents/config/) and its [syntax reference](https://adk.dev/api-reference/agentconfig/): the YAML format of `agent.yaml`.
