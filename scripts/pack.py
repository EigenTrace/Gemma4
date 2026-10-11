#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml>=6"]
# ///
"""Validate submission/ and zip it to dist/submission.zip.

The checks mirror the rules in docs/harness-notes.md. They catch the mistakes
that would waste a daily submission, but they can't prove the harness accepts
the agent; the TEST notebook does that. Errors stop the build; warnings don't.

Usage: uv run scripts/pack.py [--check]
"""
import argparse
import datetime as dt
import hashlib
import subprocess
import sys
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "submission"
DIST = ROOT / "dist"

MODEL = "gemma-4-31b-it-qat-w4a16-ct"
KNOWN_TOOLS = {
    "run_command", "read_file", "edit_file", "write_file", "submit_patch", "get_status",
    "get_code_neighbors", "get_code_subgraph", "search_similar_code",
    "run_skill_script", "load_skill_resource",
}
EVAL_KEYS = {"timeout_seconds", "max_tool_calls", "max_time_minutes", "max_turns"}
TEXT_EXT = {".yaml", ".yml", ".md", ".txt", ".json", ".jinja", ".j2"}
SCRIPT_EXT = {".py", ".sh"}             # only expected inside skills/
WEIGHT_EXT = {".safetensors", ".bin"}   # only expected inside adapters/
PATH_EXT = TEXT_EXT | WEIGHT_EXT
MAX_BYTES = 3 * 1024**3

N_TASKS = 120           # approximate size of the hidden test set
SETUP_MIN = 1.0         # guessed sandbox setup per task; measure it in the TEST notebook
LIMIT_MIN = 12 * 60     # whole run, setup included
TOKENS_PER_SEC = 25     # scorer generation speed

errors: list[str] = []
warnings: list[str] = []


# --- YAML that tolerates custom tags such as !include -------------------------
class Tagged:
    def __init__(self, tag: str, value):
        self.tag, self.value = tag, value


class Loader(yaml.SafeLoader):
    pass


def _any_tag(loader, suffix, node):
    if isinstance(node, yaml.ScalarNode):
        value = loader.construct_scalar(node)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node, deep=True)
    else:
        value = loader.construct_mapping(node, deep=True)
    return Tagged("!" + suffix, value)


Loader.add_multi_constructor("!", _any_tag)


def walk(obj, key=None):
    """Yield (key, value) for every value in a parsed YAML tree."""
    yield key, obj
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v, key)
    elif isinstance(obj, Tagged) and not isinstance(obj.value, str):
        yield from walk(obj.value, key)


def resolves(ref: str, base: Path) -> bool:
    return (base / ref).exists() or (SRC / ref).exists()


def rel(p: Path) -> str:
    return p.relative_to(SRC).as_posix()


# --- checks ------------------------------------------------------------------
def check_files() -> list[Path]:
    if not SRC.is_dir():
        sys.exit("No submission/ folder. Run: uv run scripts/init_submission.py")
    if not (SRC / "agent.yaml").is_file():
        errors.append("agent.yaml must sit at the root of submission/")
    for extra in sorted(p.name for p in SRC.glob("*.y*ml") if p.name not in ("agent.yaml", "eval_config.yaml")):
        warnings.append(f"extra YAML at the root: {extra} (the harness expects one root agent config)")

    files, total = [], 0
    for p in sorted(SRC.rglob("*")):
        parts = p.relative_to(SRC).parts
        if any(part.startswith(".") or part == "__pycache__" for part in parts):
            continue  # hidden files and caches are left out of the zip
        if p.is_symlink():
            errors.append(f"symlink not allowed: {rel(p)}")
            continue
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext in SCRIPT_EXT and parts[0] != "skills":
            warnings.append(f"script outside skills/: {rel(p)}")
        elif ext in WEIGHT_EXT and "adapters" not in parts:
            warnings.append(f"weights outside an adapters/ folder: {rel(p)}")
        elif ext not in TEXT_EXT | SCRIPT_EXT | WEIGHT_EXT:
            warnings.append(f"unusual file type: {rel(p)}")
        total += p.stat().st_size
        files.append(p)
    if total > MAX_BYTES:
        errors.append(f"submission is {total / 1024**3:.2f} GiB; the limit is 3 GiB")
    return files


def check_yaml(path: Path) -> dict | None:
    try:
        doc = yaml.load(path.read_text(), Loader=Loader)
    except yaml.YAMLError as e:
        errors.append(f"{rel(path)}: invalid YAML: {e}")
        return None
    base = path.parent
    for key, val in walk(doc):
        if isinstance(val, Tagged) and isinstance(val.value, str) and not resolves(val.value, base):
            errors.append(f"{rel(path)}: {val.tag} target not found: {val.value}")
        elif key == "config_path" and isinstance(val, str) and not resolves(val, base):
            errors.append(f"{rel(path)}: config_path not found: {val}")
        elif key == "adapter" and isinstance(val, str) and not resolves(val, base):
            errors.append(f"{rel(path)}: adapter not found: {val}")
        elif key == "model" and isinstance(val, str) and val != MODEL:
            warnings.append(f"{rel(path)}: model is {val!r}; the competition model is {MODEL!r}")
        elif key == "tools" and isinstance(val, list):
            for item in val:
                name = item.get("name") if isinstance(item, dict) else item
                if isinstance(name, str) and name not in KNOWN_TOOLS:
                    warnings.append(f"{rel(path)}: tool {name!r} is not a known harness tool")
        elif (isinstance(val, str) and not val.startswith("/") and len(val) < 200
              and not any(c.isspace() for c in val) and Path(val).suffix.lower() in PATH_EXT
              and not resolves(val, base)):
            warnings.append(f"{rel(path)}: {key}: {val!r} looks like a file path but doesn't exist")
    return doc if isinstance(doc, dict) else None


def check_budget(eval_doc: dict | None, sampling: dict | None) -> str:
    if eval_doc is None:
        warnings.append("no eval_config.yaml: the harness defaults apply (the sample's are 1 minute per task)")
        return "budget: harness defaults"
    ev = eval_doc.get("evaluation")
    if not isinstance(ev, dict):
        errors.append("eval_config.yaml: settings must sit under a top-level 'evaluation:' key")
        return "budget: invalid"
    for k in sorted(set(ev) - EVAL_KEYS):
        warnings.append(f"eval_config.yaml: unknown setting {k!r}")
    t = ev.get("max_time_minutes")
    if not isinstance(t, (int, float)):
        warnings.append("eval_config.yaml: max_time_minutes not set")
        return "budget: max_time_minutes not set"
    est = N_TASKS * (t + SETUP_MIN)
    line = f"budget: {t} min/task -> about {est / 60:.1f} h for {N_TASKS} tasks (limit {LIMIT_MIN // 60} h)"
    if est > LIMIT_MIN:
        errors.append(f"{line}. The whole submission would error.")
    elif est > 0.9 * LIMIT_MIN:
        warnings.append(f"{line}. Little margin.")
    think = next((v for k, v in walk(sampling) if k == "thinking_budget"), None)
    if isinstance(think, int) and think > 0:
        line += f"; a full think ({think} tokens) takes about {think / TOKENS_PER_SEC:.0f} s"
    return line


def git_state() -> str:
    try:
        head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", "submission"],
                               capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    if dirty:
        warnings.append("submission/ has uncommitted changes; commit before testing so results map to a commit")
        return head + "-dirty"
    return head


# --- build -------------------------------------------------------------------
def build(files: list[Path], budget: str, git: str) -> None:
    DIST.mkdir(exist_ok=True)
    for name in ("submission.zip", "BUILD_INFO.txt", "dev_set.txt"):
        (DIST / name).unlink(missing_ok=True)

    out = DIST / "submission.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:  # fixed order and timestamps: same content -> same zip
            info = zipfile.ZipInfo(rel(p), date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, p.read_bytes())

    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        if "agent.yaml" not in names or z.testzip() is not None:
            sys.exit("Built zip failed its self-check (agent.yaml missing at the root, or corrupt).")

    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    built = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    info = [f"build {digest[:8]}", f"git {git}", f"built {built}", budget, "files:"]
    info += [f"  {n}" for n in names]
    (DIST / "BUILD_INFO.txt").write_text("\n".join(info) + "\n")
    print(f"OK  dist/submission.zip  build {digest[:8]}  git {git}  "
          f"{len(names)} files, {out.stat().st_size / 1024:.1f} KB")


def main() -> None:
    ap = argparse.ArgumentParser(description="Validate submission/ and build dist/submission.zip.")
    ap.add_argument("--check", action="store_true", help="validate only, don't build")
    args = ap.parse_args()

    files = check_files()
    docs = {rel(p): check_yaml(p) for p in files if p.suffix.lower() in (".yaml", ".yml")}
    budget = check_budget(docs.get("eval_config.yaml"), docs.get("configs/sampling.yaml"))
    git = git_state()

    print(budget)
    for w in warnings:
        print(f"WARN   {w}")
    for e in errors:
        print(f"ERROR  {e}")
    if errors:
        sys.exit(f"{len(errors)} error(s); nothing built.")
    if not args.check:
        build(files, budget, git)


if __name__ == "__main__":
    main()
