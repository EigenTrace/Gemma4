#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml>=6"]
# ///
"""Validate submission/ and zip it to dist/submission.zip.

The checks follow data/HARNESS_README.md (sections 2, 3 and 7). They catch the
mistakes that would waste a daily submission, but they can't prove the harness
accepts the agent; a TEST run does that. Errors stop the build; warnings don't.

Usage: uv run scripts/pack.py [--check]
"""
import argparse
import datetime as dt
import hashlib
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "submission"
DIST = ROOT / "dist"

# Allowed base models (31B at launch; 12B/E4B/E2B added 2026-10-11, discussion 748287).
# Every agent in a submission must use the same one.
MODELS = {
    "gemma-4-31b-it-qat-w4a16-ct",
    "gemma-4-12b-it-qat-w4a16-ct",
    "gemma-4-e4b-it-qat-w4a16-ct",
    "gemma-4-e2b-it-qat-w4a16-ct",
}
ROOT_CONFIGS = {"agent.yaml", "agent.yml", "root_agent.yaml", "root_agent.yml"}
KNOWN_TOOLS = {
    "run_command", "submit_patch", "get_status", "read_file", "edit_file", "write_file",
    "get_code_neighbors", "search_similar_code", "get_code_subgraph",
}
ALLOWED_EXT = {".yaml", ".yml", ".md", ".txt", ".py", ".json", ".safetensors"}
EVAL_KEYS = {"timeout_seconds", "max_tool_calls", "max_time_minutes", "max_turns"}
FORBIDDEN_GEN_KEYS = {"tools", "system_instruction", "http_options", "safety_settings", "response_schema"}
STATE_VARS = {"problem_description"}           # always in session state
OPTIONAL_STATE_VARS = {"hints"}                # only present when the task has hints
MAX_BYTES = 3 * 1024**3
MAX_FILES = 10_000
MAX_TOKENS = 32_768

N_TASKS = 120           # approximate size of the hidden test set
SETUP_MIN = 1.0         # guessed sandbox setup per task (outside max_time_minutes); measure in TEST runs
LIMIT_MIN = 12 * 60     # whole run, setup included
TOKENS_PER_SEC = 25     # scorer generation speed

errors: list[str] = []
warnings: list[str] = []


# --- YAML that keeps custom tags such as !include ------------------------------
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


def rel(p: Path) -> str:
    try:
        return p.resolve().relative_to(SRC.resolve()).as_posix()
    except ValueError:
        return str(p)


def inside_src(p: Path) -> bool:
    try:
        p.resolve().relative_to(SRC.resolve())
        return True
    except ValueError:
        return False


def load_yaml(path: Path):
    try:
        return yaml.load(path.read_text(encoding="utf-8"), Loader=Loader)
    except (yaml.YAMLError, UnicodeDecodeError) as e:
        errors.append(f"{rel(path)}: invalid YAML: {e}")
        return None


def resolve_include(tag: Tagged, where: Path) -> Path | None:
    """!include paths are relative to the file that contains them."""
    ref = tag.value
    if tag.tag != "!include":
        errors.append(f"{rel(where)}: unsupported YAML tag {tag.tag}")
        return None
    if not isinstance(ref, str) or ref.startswith("/") or "\0" in ref:
        errors.append(f"{rel(where)}: bad !include path {ref!r}")
        return None
    target = where.parent / ref
    if not inside_src(target):
        errors.append(f"{rel(where)}: !include {ref} points outside submission/")
        return None
    if not target.is_file():
        errors.append(f"{rel(where)}: !include target not found: {ref}")
        return None
    return target


def deref(value, where: Path):
    """Follow an !include so the included content can be checked."""
    if isinstance(value, Tagged):
        target = resolve_include(value, where)
        if target is None:
            return None, where
        if target.suffix in (".yaml", ".yml"):
            return load_yaml(target), target
        return target.read_text(encoding="utf-8"), target
    return value, where


# --- checks --------------------------------------------------------------------
def check_files() -> list[Path]:
    if not SRC.is_dir():
        sys.exit("No submission/ folder. Run: uv run scripts/init_submission.py")
    roots = sorted(p.name for p in SRC.iterdir() if p.name in ROOT_CONFIGS)
    if len(roots) != 1:
        errors.append(f"need exactly one root config ({', '.join(sorted(ROOT_CONFIGS))}); found {roots or 'none'}")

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
        if p.suffix.lower() not in ALLOWED_EXT:
            errors.append(f"file type not allowed: {rel(p)} (allowed: {' '.join(sorted(ALLOWED_EXT))})")
        total += p.stat().st_size
        files.append(p)
    if total > MAX_BYTES:
        errors.append(f"submission is {total / 1024**3:.2f} GiB; the limit is 3 GiB")
    if len(files) > MAX_FILES:
        errors.append(f"{len(files)} files; the limit is {MAX_FILES}")
    return files


def check_instruction(text: str, where: Path) -> None:
    """ADK fills {name} from session state; an unknown name crashes the agent at runtime."""
    for m in re.finditer(r"\{+([^{}]*)\}+", text):
        name = m.group(1).strip()
        bare = name.rstrip("?")
        if not re.fullmatch(r"(app:|user:|temp:)?[A-Za-z_][A-Za-z0-9_]*", bare) or name.endswith("?"):
            continue  # not a state reference, or explicitly optional
        if bare in OPTIONAL_STATE_VARS:
            warnings.append(f"{rel(where)}: {{{bare}}} is missing when a task has no hints; write {{{bare}?}}")
        elif bare not in STATE_VARS:
            errors.append(f"{rel(where)}: {{{bare}}} will be read as a session-state variable and crash; "
                          f"rephrase it without braces or write {{{bare}?}}")
    for line in text.splitlines():
        if re.search(r"\bpip3? install\b", line):
            warnings.append(f"{rel(where)}: mentions pip install, but the sandbox is offline: {line.strip()[:80]}")

def check_generation(cfg, where: Path) -> dict:
    if not isinstance(cfg, dict):
        errors.append(f"{rel(where)}: generate_content_config must be a mapping")
        return {}
    for k in sorted(FORBIDDEN_GEN_KEYS & set(cfg)):
        errors.append(f"{rel(where)}: '{k}' is not allowed in generate_content_config")
    mot = cfg.get("max_output_tokens")
    if mot is not None and not (isinstance(mot, int) and 1 <= mot <= MAX_TOKENS):
        errors.append(f"{rel(where)}: max_output_tokens must be 1..{MAX_TOKENS}")
    think = cfg.get("thinking_config") or {}
    tb = think.get("thinking_budget") if isinstance(think, dict) else None
    if tb is not None and not (isinstance(tb, int) and 0 <= tb <= MAX_TOKENS):
        errors.append(f"{rel(where)}: thinking_budget must be 0..{MAX_TOKENS}")
    if isinstance(think, dict) and "thinking_level" in think:
        warnings.append(f"{rel(where)}: drop thinking_level; with vLLM use thinking_budget + include_thoughts")
    return cfg


def check_agent(path: Path, seen: set, summary: dict) -> None:
    """Check one agent config and everything it references."""
    key = path.resolve()
    if key in seen:
        return
    seen.add(key)
    doc = load_yaml(path)
    if not isinstance(doc, dict):
        if doc is not None:
            errors.append(f"{rel(path)}: an agent config must be a mapping")
        return

    if doc.get("agent_class", "LlmAgent") == "LlmAgent":
        model = doc.get("model")
        if model is None:
            errors.append(f"{rel(path)}: missing model")
        elif str(model).split("/")[-1] not in MODELS:
            errors.append(f"{rel(path)}: model {model!r} is not allowed ({', '.join(sorted(MODELS))})")
        else:
            summary.setdefault("models", set()).add(str(model).split("/")[-1])

    adapter = doc.get("adapter")
    if adapter is not None:
        a = SRC / "adapters"
        if not ((a / str(adapter)).is_dir() or (a / f"{adapter}.safetensors").is_file()):
            errors.append(f"{rel(path)}: adapter {adapter!r} not found under adapters/")

    for k in ("instruction", "global_instruction"):
        if k in doc:
            text, src = deref(doc[k], path)
            if isinstance(text, str):
                check_instruction(text, src)

    if "generate_content_config" in doc:
        cfg, src = deref(doc["generate_content_config"], path)
        if cfg is not None:
            summary.setdefault("gen", check_generation(cfg, src))

    def follow(ref, label):
        if not isinstance(ref, str):
            errors.append(f"{rel(path)}: {label} must be a path string")
            return
        target = path.parent / ref
        if not target.is_file() and (SRC / ref).is_file():
            warnings.append(f"{rel(path)}: {label} {ref} only resolves from the submission root")
            target = SRC / ref
        if not target.is_file() or not inside_src(target):
            errors.append(f"{rel(path)}: {label} not found: {ref}")
            return
        check_agent(target, seen, summary)

    for item in doc.get("tools") or []:
        if isinstance(item, str):
            if item not in KNOWN_TOOLS:
                errors.append(f"{rel(path)}: unknown tool {item!r} (known: {', '.join(sorted(KNOWN_TOOLS))})")
            summary.setdefault("tools", set()).add(item)
        elif isinstance(item, dict) and "agent_tool" in item:
            follow((item["agent_tool"] or {}).get("config_path"), "agent_tool config_path")
        elif not isinstance(item, dict):
            errors.append(f"{rel(path)}: unexpected tools entry {item!r}")
    for sub in doc.get("sub_agents") or []:
        if isinstance(sub, dict) and "config_path" in sub:
            follow(sub["config_path"], "sub_agents config_path")
    for skill in doc.get("skills") or []:
        if not (path.parent / str(skill) / "SKILL.md").is_file() and not (SRC / str(skill) / "SKILL.md").is_file():
            errors.append(f"{rel(path)}: skill {skill!r} has no SKILL.md")


def check_budget(gen: dict) -> str:
    path = SRC / "eval_config.yaml"
    if not path.is_file():
        errors.append("no eval_config.yaml: the harness would default to 60 min per task and blow the 12 h limit")
        return "budget: missing"
    doc = load_yaml(path)
    ev = doc.get("evaluation") if isinstance(doc, dict) else None
    if not isinstance(ev, dict):
        errors.append("eval_config.yaml: settings must sit under a top-level 'evaluation:' key")
        return "budget: invalid"
    for k in sorted(set(ev) - EVAL_KEYS):
        warnings.append(f"eval_config.yaml: unknown setting {k!r}")
    t = ev.get("max_time_minutes")
    if not isinstance(t, (int, float)):
        errors.append("eval_config.yaml: set max_time_minutes (the default is 60)")
        return "budget: max_time_minutes missing"
    est = N_TASKS * (t + SETUP_MIN)
    line = (f"budget: {t} min/task, {ev.get('max_tool_calls', 100)} tool calls, "
            f"{ev.get('timeout_seconds', 300)} s/command -> worst case about {est / 60:.1f} h "
            f"for {N_TASKS} tasks (limit {LIMIT_MIN // 60} h)")
    # Worst case assumes every task uses its full time. Most finish early (a public notebook
    # scores with 8 min/task), so going over is a warning: check real averages in TEST runs.
    if est > 2 * LIMIT_MIN:
        errors.append(f"{line}. Far over the limit even if many tasks finish early.")
    elif est > LIMIT_MIN:
        warnings.append(f"{line}. Fits only if the average task finishes in about "
                        f"{LIMIT_MIN / N_TASKS - SETUP_MIN:.1f} min; check avg_agent_minutes in TEST runs.")
    think = ((gen or {}).get("thinking_config") or {}).get("thinking_budget")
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


# --- build ---------------------------------------------------------------------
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
        if not ROOT_CONFIGS & set(names) or z.testzip() is not None:
            sys.exit("Built zip failed its self-check (no root config, or corrupt).")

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
    summary: dict = {}
    seen: set = set()
    for name in sorted(ROOT_CONFIGS):
        if (SRC / name).is_file():
            check_agent(SRC / name, seen, summary)
    for p in files:  # standalone agent configs are validated by the harness too
        if p.suffix in (".yaml", ".yml") and p.parent.name == "sub_agents":
            check_agent(p, seen, summary)
    if len(summary.get("models", ())) > 1:
        errors.append(f"agents use different models {sorted(summary['models'])}; all must use the same one")
    budget = check_budget(summary.get("gen", {}))
    git = git_state()

    print(budget)
    if summary.get("models"):
        print("model: " + ", ".join(sorted(summary["models"])))
    if summary.get("tools"):
        print("tools: " + ", ".join(sorted(summary["tools"])))
    for w in dict.fromkeys(warnings):  # dedupe: shared files are checked once per agent
        print(f"WARN   {w}")
    for e in dict.fromkeys(errors):
        print(f"ERROR  {e}")
    if errors:
        sys.exit(f"{len(dict.fromkeys(errors))} error(s); nothing built.")
    if not args.check:
        build(files, budget, git)


if __name__ == "__main__":
    main()
