# learn/: an agent from scratch

Four small scripts, each adding one piece, written to understand what the competition harness does before tuning an agent that runs inside it. They call Gemma 4 through the Gemini API.

| Script | What it shows |
|---|---|
| `01_hello.py` | One model call: lists the Gemma models the key can use, then prints a reply and its token usage. |
| `02_by_hand.py` | Tool calling with no function-calling API. The tool is described in plain text, the model replies with JSON, and the script parses it, runs the tool and sends the result back. |
| `03_native.py` | The same loop with the API's built-in function calling. Prints the tool declaration and measures how many prompt tokens it adds to every step. |
| `04_agent.py` | A toy coding agent in the same shape as the competition harness: a Docker sandbox with no network, three tools (`run_command`, `edit_file`, `submit`), a step budget, then grading in a fresh container against a hidden test. |

`toy_project/` is the project the toy agent works on. Its `chunks()` function drops the last chunk when a list doesn't divide evenly, and its own tests don't catch that. `toy_hidden/` holds the hidden test used for grading, which does.

## Running them

Put a Gemini API key in `.config/gemini_api_key` at the repository root (the folder is gitignored), then:

```bash
uv run learn/01_hello.py
uv run learn/02_by_hand.py
uv run learn/03_native.py

docker pull python:3.12-slim   # 04 needs Docker running
uv run learn/04_agent.py
```
