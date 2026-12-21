# /// script
# requires-python = ">=3.10"
# dependencies = ["google-genai>=1.0"]
# ///
"""Step 3: the same loop with the API's built-in function calling.

The tool is now a plain Python function with type hints and a docstring, which
is how the competition harness defines its tools. The SDK turns it into a tool
declaration, the server turns the model's call into a name plus arguments, and
we still run the tool and send the result back ourselves.
"""
import json
from pathlib import Path

from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parents[1]
client = genai.Client(
    api_key=(ROOT / ".config" / "gemini_api_key").read_text().strip(),
    # Retry server errors (500, 503, 429, ...) up to 5 times, waiting longer each time.
    # Without this the SDK tries each request once and crashes on the first error.
    http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=5)),
)
MODEL = "gemma-4-31b-it"
QUESTION = ("What does submission/configs/model.yaml set? "
            "If a file doesn't exist, say so instead of guessing other paths.")


def read_file(filepath: str) -> str:
    """Read a text file from the repository.

    Args:
        filepath: Path relative to the repository root, e.g. "README.md".
    """
    p = (ROOT / filepath).resolve()
    if ROOT not in p.parents or ".config" in p.parts:
        return "error: access denied"
    if not p.is_file():
        return f"error: no such file: {filepath}"
    return p.read_text()[:5000]


# A second tool. It is not registered in TOOLS or the config below; add it there to let the
# model list folders.
def list_dir(path: str) -> str:
    """List the files and folders inside a directory of the repository.

    Args:
        path: Directory relative to the repository root, e.g. "submission" or "." for the root.
    """
    p = (ROOT / path).resolve()
    if (p != ROOT and ROOT not in p.parents) or ".config" in p.parts:
        return "error: access denied"
    if not p.is_dir():
        return f"error: not a directory: {path}"
    return "\n".join(sorted(c.name + "/" * c.is_dir() for c in p.iterdir() if c.name != ".config"))


TOOLS = {"read_file": read_file}

# 1. The menu: the declaration the SDK builds from the function and sends with every request.
decl = types.FunctionDeclaration.from_callable_with_api_option(callable=read_file, api_option="GEMINI_API")
print("Tool declaration:")
print(json.dumps(decl.model_dump(mode="json", exclude_none=True), indent=2))

# 2. Its price: the same question once without tools, for comparison with step 1 below.
without = client.models.generate_content(model=MODEL, contents=QUESTION).usage_metadata.prompt_token_count

config = types.GenerateContentConfig(
    tools=[read_file],
    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),  # we run the loop
)
history = [types.Content(role="user", parts=[types.Part(text=QUESTION)])]

# 3. The loop.
for step in range(1, 9):
    reply = client.models.generate_content(model=MODEL, contents=history, config=config)
    u = reply.usage_metadata
    print(f"\n=== step {step}: {u.prompt_token_count} tokens in, "
          f"{u.candidates_token_count} out, {u.thoughts_token_count} thinking")
    if step == 1:
        print(f"    (without the tool: {without} in, so the declaration costs "
              f"{u.prompt_token_count - without} tokens on every step)")
    turn = reply.candidates[0].content
    history.append(turn)  # the model's turn, exactly as returned
    said = " ".join(p.text for p in turn.parts or [] if p.text and not p.thought)
    if said:
        print("MODEL:", said)
    if not reply.function_calls:
        break  # no tool call means the model is done

    results = []
    for call in reply.function_calls:  # one turn can contain several calls
        args = dict(call.args or {})
        print(f"CALL: {call.name}({args})")
        try:
            result = TOOLS[call.name](**args)
        except Exception as e:  # unknown tool or wrong arguments: tell the model
            result = f"error: {type(e).__name__}: {e}"
        print("RESULT:", result.strip()[:200])
        results.append(types.Part.from_function_response(name=call.name, response={"result": result}))
    history.append(types.Content(role="user", parts=results))
