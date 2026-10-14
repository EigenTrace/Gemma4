# /// script
# requires-python = ">=3.10"
# dependencies = ["google-genai>=1.0"]
# ///
"""Lesson 2, step 2: a tool call done by hand.

No function-calling API here. We describe the tool in plain text, the model
replies with JSON, and this script (the "harness") parses it, runs the tool,
and sends the result back as the next message.
"""
import json
from pathlib import Path

from google import genai

ROOT = Path(__file__).resolve().parents[1]
client = genai.Client(api_key=(ROOT / ".config" / "gemini_api_key").read_text().strip())
MODEL = "gemma-4-31b-it"

INSTRUCTIONS = """You can use one tool:
  read_file(path) -> the text of a file in this repo. path is relative, e.g. "README.md".
To call it, reply with only this JSON and nothing else:
  {"tool": "read_file", "args": {"path": "..."}}
When you can answer, reply with only:
  {"answer": "..."}"""
QUESTION = "Which model does submission/agent.yaml use, and what temperature does it sample at?"


def read_file(path: str) -> str:
    p = (ROOT / path).resolve()
    if ROOT not in p.parents or ".config" in p.parts:  # the harness decides what the model may touch
        return "error: access denied"
    if not p.is_file():
        return f"error: no such file: {path}"
    return p.read_text()[:5000]


TOOLS = {"read_file": read_file}


def parse(text: str) -> dict:
    """Pull the JSON object out of the reply (models like to wrap it in ```json fences)."""
    return json.loads(text[text.find("{") : text.rfind("}") + 1])


history = [{"role": "user", "parts": [{"text": f"{INSTRUCTIONS}\n\nQuestion: {QUESTION}"}]}]

for step in range(1, 6):
    reply = client.models.generate_content(model=MODEL, contents=history)
    text = reply.text or ""
    u = reply.usage_metadata
    print(f"\n=== step {step}: {u.prompt_token_count} tokens in, "
          f"{u.candidates_token_count} out, {u.thoughts_token_count} thinking")
    print("MODEL:", text)
    history.append({"role": "model", "parts": [{"text": text}]})

    try:
        msg = parse(text)
        if "answer" in msg:
            break
        result = TOOLS[msg["tool"]](**msg["args"])
    except Exception as e:  # bad JSON, unknown tool, wrong arguments: tell the model, as a harness does
        result = f"error: {type(e).__name__}: {e}. Reply with only the JSON."
    print("HARNESS:", result.strip()[:300])
    history.append({"role": "user", "parts": [{"text": f"Tool result:\n{result}"}]})

print(f"\nThe history now has {len(history)} messages. Every step re-sent all of them.")
