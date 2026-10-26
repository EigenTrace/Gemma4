# /// script
# requires-python = ">=3.10"
# dependencies = ["google-genai>=1.0"]
# ///
"""Lesson 2, step 4: a toy coding agent, in the same shape as the competition harness.

Phase 1 (the agent): copy learn/toy_project to a temp folder, start a Docker
container that sees only that copy (no network, limited memory and CPU), and
let the model fix the issue with three tools: run_command, edit_file, submit.

Phase 2 (grading): take the agent's changed code (test files reset), add a
hidden test it never saw, and run all tests in a fresh container.

Needs Docker Desktop running and the image: docker pull python:3.12-slim
Run:  uv run learn/04_agent.py                      (Gemma 4 31B)
      uv run learn/04_agent.py gemma-4-26b-a4b-it   (another model, e.g. when 31B is overloaded)
"""
import difflib
import logging
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "learn" / "toy_project"
HIDDEN_TEST = ROOT / "learn" / "toy_hidden" / "test_hidden.py"
IMAGE = "python:3.12-slim"
MODEL = sys.argv[1] if len(sys.argv) > 1 else "gemma-4-31b-it"
MAX_STEPS = 4

client = genai.Client(
    api_key=(ROOT / ".config" / "gemini_api_key").read_text().strip(),
    # Give up on a request after 120 s, and retry server errors (500, 503, 504, 429...) up to 5 times.
    http_options=types.HttpOptions(timeout=120_000, retry_options=types.HttpRetryOptions(attempts=7)),
)
logging.basicConfig(level=logging.WARNING, format="(%(message).120s)")
logging.getLogger("google_genai._api_client").setLevel(logging.INFO)  # print a line on each retry
sys.stdout.reconfigure(line_buffering=True)  # show output immediately, even when piped to a file

ISSUE = """chunks() drops the last chunk when the list doesn't divide evenly.
chunks([1, 2, 3, 4, 5], 2) returns [[1, 2], [3, 4]], but it should return [[1, 2], [3, 4], [5]]."""

TASK = f"""You are fixing an issue in a small Python project. The project is in /workspace, and
every command you run executes there, inside an offline sandbox (no internet, no pip install).

Issue:
{ISSUE}

How to work:
- Look around with run_command (ls, cat -n, grep).
- Change files with edit_file. Keep the fix small.
- Run the tests with: python -m unittest -v
- Check your fix on the example from the issue before you finish.
- When you are done, call submit. You have at most {MAX_STEPS} steps.

At the constrain of steps, you need to Combine multiple commands into one command.
"""


# ---------- the sandbox ----------

def docker(*args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)


def start_sandbox(folder: Path) -> str:
    """Start a container that sees only `folder` (as /workspace). Returns its id."""
    r = docker("run", "-d", "--rm",
               "--network", "none",              # no internet
               "--memory", "512m", "--cpus", "1",  # resource limits
               "-e", "PYTHONDONTWRITEBYTECODE=1",  # no __pycache__ clutter
               "-v", f"{folder}:/workspace", "-w", "/workspace",
               IMAGE, "sleep", "infinity")
    if r.returncode != 0:
        sys.exit(f"Could not start the sandbox. Is Docker Desktop running?\n{r.stderr}")
    return r.stdout.strip()


# ---------- the tools (what the model may do) ----------

def run_command(command: str) -> str:
    """Run a bash command in /workspace inside the sandbox and return its exit code and output.

    Args:
        command: The bash command to run, e.g. "ls" or "python -m unittest -v".
    """
    try:
        r = docker("exec", SANDBOX, "timeout", "30", "bash", "-c", command, timeout=40)
    except subprocess.TimeoutExpired:
        return "error: the command did not finish"
    note = " (killed after 30 s)" if r.returncode == 124 else ""
    return f"exit code {r.returncode}{note}\n" + (r.stdout + r.stderr)[-4000:]  # errors are usually at the end


def edit_file(path: str, old: str, new: str) -> str:
    """Replace one exact piece of text in a file.

    Args:
        path: File path relative to /workspace, e.g. "listutils.py".
        old: The exact text to replace. It must appear exactly once in the file.
        new: The text to put in its place.
    """
    p = (WORK / path).resolve()
    if WORK not in p.parents:
        return "error: path must be inside /workspace"
    if not p.is_file():
        return f"error: no such file: {path}"
    text = p.read_text()
    n = text.count(old)
    if n != 1:
        return f"error: old text found {n} times; it must match exactly once (copy it from cat -n output, include more lines)"
    p.write_text(text.replace(old, new))
    return f"ok: edited {path}"


def submit(summary: str) -> str:
    """Finish the task. Call this once your fix is done and tested.

    Args:
        summary: One sentence describing the change.
    """
    return "submitted"


TOOLS = {f.__name__: f for f in (run_command, edit_file, submit)}


# ---------- phase 1: the agent loop ----------

def run_agent() -> None:
    config = types.GenerateContentConfig(
        tools=list(TOOLS.values()),
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    history = [types.Content(role="user", parts=[types.Part(text=TASK)])]
    for step in range(1, MAX_STEPS + 1):
        t0 = time.time()
        reply = client.models.generate_content(model=MODEL, contents=history, config=config)
        u = reply.usage_metadata
        print(f"\n=== step {step} ({time.time() - t0:.0f} s): {u.prompt_token_count} in, "
              f"{u.candidates_token_count} out, {u.thoughts_token_count} thinking")
        turn = reply.candidates[0].content
        history.append(turn)
        said = " ".join(p.text for p in turn.parts or [] if p.text and not p.thought)
        if said:
            print("MODEL:", said[:500])
        if not reply.function_calls:
            print("(no tool call: the model stopped without submitting)")
            return

        results, submitted = [], False
        for call in reply.function_calls:
            args = dict(call.args or {})
            print(f"CALL: {call.name}({str(args)[:300]})")
            try:
                result = TOOLS[call.name](**args)
            except Exception as e:  # unknown tool or wrong arguments: tell the model
                result = f"error: {type(e).__name__}: {e}"
            submitted |= call.name == "submit"
            print("RESULT:", result.strip()[:400])
            result += f"\n[{MAX_STEPS - step} steps left]"  # budget awareness, like the harness's budget_warning
            results.append(types.Part.from_function_response(name=call.name, response={"result": result}))
        history.append(types.Content(role="user", parts=results))
        if submitted:
            return
    print(f"\n(out of steps: {MAX_STEPS} used without submitting)")


# ---------- after the run: the patch and the grade ----------

def show_patch() -> None:
    print("\n=== the agent's patch")
    for f in sorted(WORK.rglob("*")):
        rel = f.relative_to(WORK)
        if f.is_dir() or "__pycache__" in rel.parts:
            continue
        try:
            before = (PROJECT / rel).read_text().splitlines(keepends=True) if (PROJECT / rel).exists() else []
            after = f.read_text().splitlines(keepends=True)
        except UnicodeDecodeError:
            print(f"(binary file skipped: {rel})")
            continue
        sys.stdout.writelines(difflib.unified_diff(before, after, f"a/{rel}", f"b/{rel}"))


def grade() -> bool:
    """Phase 2: fresh copy, agent's non-test files, original tests plus the hidden one, new container."""
    folder = WORK.parent / "grade"
    shutil.copytree(PROJECT, folder)
    for f in WORK.rglob("*.py"):
        rel = f.relative_to(WORK)
        if not rel.name.startswith("test_"):  # changes to tests are thrown away, like in the competition
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, folder / rel)
    shutil.copy2(HIDDEN_TEST, folder / HIDDEN_TEST.name)
    cid = start_sandbox(folder)
    try:
        r = docker("exec", cid, "timeout", "60", "python", "-m", "unittest", "-v", timeout=90)
    finally:
        docker("rm", "-f", cid)
    print("\n=== grading (hidden tests included)\n" + (r.stdout + r.stderr)[-2500:])
    return r.returncode == 0


if __name__ == "__main__":
    WORK = Path(tempfile.mkdtemp(prefix="toy-agent-", dir="/tmp")).resolve() / "workspace"
    shutil.copytree(PROJECT, WORK)
    SANDBOX = start_sandbox(WORK)
    print(f"Model: {MODEL}\nWorkspace: {WORK}\nSandbox: container {SANDBOX[:12]}")
    try:
        run_agent()
    finally:
        docker("rm", "-f", SANDBOX)
    show_patch()
    print("RESOLVED" if grade() else "NOT RESOLVED")
