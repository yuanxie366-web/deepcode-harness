from __future__ import annotations

import subprocess
import json
from pathlib import Path

from harness.checkpoint import create_checkpoint, list_checkpoints, rollback_checkpoint


ALLOWED_COMMANDS = {"pwd", "ls", "pytest", "python", "python3"}
DEFAULT_DENY_COMMANDS = {"rm", "sudo", "chmod", "chown"}
DEFAULT_IGNORE_DIRS = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    ".venv",
    "node_modules",
    "reports",
    "sessions",
}


def load_hook_policy(cwd: str = ".") -> tuple[set[str], set[str]]:
    root = Path(cwd).resolve()
    hooks_path = root / ".whale" / "hooks.json"
    if not hooks_path.exists():
        return set(ALLOWED_COMMANDS), set(DEFAULT_DENY_COMMANDS)
    data = json.loads(hooks_path.read_text(encoding="utf-8"))
    allow = set(data.get("allow_commands") or ALLOWED_COMMANDS)
    deny = set(data.get("deny_commands") or DEFAULT_DENY_COMMANDS)
    return allow, deny


def list_files(root: str = ".") -> list[str]:
    base = Path(root).resolve()
    files: list[str] = []
    for path in base.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(base)
        if any(part in DEFAULT_IGNORE_DIRS for part in rel.parts):
            continue
        files.append(str(rel))
    return files


def read_file(path: str) -> str:
    target = Path(path).resolve()
    return target.read_text(encoding="utf-8")


def ensure_inside(root: Path, target: Path) -> None:
    if root not in target.parents and target != root:
        raise ValueError("path must stay inside workspace")


def write_file(path: str, content: str, workspace: str = ".") -> str:
    root = Path(workspace).resolve()
    target = (root / path).resolve()
    ensure_inside(root, target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"wrote {target.relative_to(root)} ({len(content)} chars)"


def replace_text(path: str, old: str, new: str, workspace: str = ".") -> str:
    root = Path(workspace).resolve()
    target = (root / path).resolve()
    ensure_inside(root, target)
    text = target.read_text(encoding="utf-8")
    if old not in text:
        raise ValueError("old text not found")
    updated = text.replace(old, new, 1)
    target.write_text(updated, encoding="utf-8")
    return f"updated {target.relative_to(root)}"


def apply_unified_patch(patch: str, workspace: str = ".") -> str:
    check = subprocess.run(
        ["git", "apply", "--check", "-"],
        cwd=workspace,
        input=patch,
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    if check.returncode != 0:
        raise ValueError((check.stderr or check.stdout).strip())

    completed = subprocess.run(
        ["git", "apply", "--whitespace=nowarn", "-"],
        cwd=workspace,
        input=patch,
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    if completed.returncode != 0:
        raise ValueError((completed.stderr or completed.stdout).strip())
    return "patch applied"


def run_command(command: list[str], cwd: str = ".") -> str:
    if not command:
        raise ValueError("command cannot be empty")
    allow, deny = load_hook_policy(cwd)
    if command[0] in deny:
        raise ValueError(f"command denied by hook policy: {command[0]}")
    if command[0] not in allow:
        raise ValueError(f"command not allowed: {command[0]}")

    completed = subprocess.run(
        command,
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    return completed.stdout + completed.stderr


def dispatch_tool(action: str, args: dict[str, object], workspace: str = ".") -> str:
    root = Path(workspace).resolve()
    if action == "list_files":
        rel = str(args.get("root") or ".")
        target = (root / rel).resolve()
        if root not in target.parents and target != root:
            raise ValueError("list_files path must stay inside workspace")
        return "\n".join(list_files(str(target))[:500])
    if action == "read_file":
        rel = str(args.get("path") or "")
        target = (root / rel).resolve()
        if root not in target.parents and target != root:
            raise ValueError("read_file path must stay inside workspace")
        return read_file(str(target))[:20_000]
    if action == "run_command":
        command = args.get("command")
        if not isinstance(command, list) or not all(isinstance(item, str) for item in command):
            raise ValueError("run_command requires command as a list of strings")
        return run_command(command, cwd=str(root))[:20_000]
    if action == "write_file":
        path = str(args.get("path") or "")
        content = str(args.get("content") or "")
        return write_file(path, content, workspace=str(root))
    if action == "replace_text":
        path = str(args.get("path") or "")
        old = str(args.get("old") or "")
        new = str(args.get("new") or "")
        return replace_text(path, old, new, workspace=str(root))
    if action == "apply_patch":
        patch = str(args.get("patch") or "")
        return apply_unified_patch(patch, workspace=str(root))
    if action == "checkpoint":
        label = str(args.get("label") or "")
        return create_checkpoint(workspace=str(root), label=label)
    if action == "list_checkpoints":
        return list_checkpoints(workspace=str(root))
    if action == "rollback":
        checkpoint = str(args.get("checkpoint") or "latest")
        return rollback_checkpoint(workspace=str(root), checkpoint=checkpoint)
    raise ValueError(f"unknown tool action: {action}")
