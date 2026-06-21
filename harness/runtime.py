from __future__ import annotations

import json
from pathlib import Path


DEFAULT_CONSTITUTION = {
    "authority_order": [
        "current_user_request",
        "workspace_AGENTS_md",
        "project_constitution",
        "fresh_tool_evidence",
        "older_memory",
    ],
    "invariants": [
        "Do not modify files outside the selected workspace.",
        "Prefer evidence from files and command output over guesses.",
        "Keep changes small and verify them.",
        "Treat DeepSeek as a replaceable model behind the harness.",
    ],
    "verification": [
        "Run a focused command after changing runtime code.",
        "Record reports and raw evidence under reports/ or sessions/.",
    ],
}


def read_text_if_exists(path: Path, max_chars: int = 100_000) -> str:
    if not path.exists() or not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")[:max_chars]


def load_constitution(workspace: Path) -> dict[str, object]:
    path = workspace / ".whale" / "constitution.json"
    if not path.exists():
        return DEFAULT_CONSTITUTION
    data = json.loads(path.read_text(encoding="utf-8"))
    merged = dict(DEFAULT_CONSTITUTION)
    merged.update(data)
    return merged


def build_system_prompt(workspace: Path, append: str = "") -> str:
    agents = read_text_if_exists(workspace / "AGENTS.md")
    constitution = load_constitution(workspace)
    parts = [
        "You are Whale Harness, a local terminal coding-agent harness inspired by CodeWhale.",
        "The model is replaceable; the harness owns provider routing, evidence, session logs, and safety rules.",
        "Use Chinese for user-facing answers unless the user asks otherwise.",
        "",
        "<authority_order>",
        json.dumps(constitution.get("authority_order", []), ensure_ascii=False, indent=2),
        "</authority_order>",
        "",
        "<project_constitution>",
        json.dumps(constitution, ensure_ascii=False, indent=2),
        "</project_constitution>",
    ]
    if agents:
        parts.extend(["", "<AGENTS.md>", agents, "</AGENTS.md>"])
    if append:
        parts.extend(["", "<extra_system_prompt>", append, "</extra_system_prompt>"])
    return "\n".join(parts)


def build_agent_loop_prompt(workspace: Path, append: str = "") -> str:
    base = build_system_prompt(workspace, append=append)
    loop_contract = """
<agent_loop_contract>
You are running inside a Claude Code-style harness with a small tool runtime.
Respond with exactly one JSON object and no markdown.

Allowed actions:
- {"thought":"why","action":"list_files","args":{"root":"."}}
- {"thought":"why","action":"read_file","args":{"path":"README.md"}}
- {"thought":"why","action":"run_command","args":{"command":["python3","-m","compileall","harness"]}}
- {"thought":"why","action":"checkpoint","args":{"label":"before editing README"}}
- {"thought":"why","action":"write_file","args":{"path":"notes/example.txt","content":"text"}}
- {"thought":"why","action":"replace_text","args":{"path":"README.md","old":"old text","new":"new text"}}
- {"thought":"why","action":"apply_patch","args":{"patch":"unified diff text"}}
- {"thought":"why","action":"list_checkpoints","args":{}}
- {"thought":"why","action":"rollback","args":{"checkpoint":"latest"}}
- {"thought":"why","action":"final","args":{"answer":"final user-facing answer in Chinese"}}

Rules:
- Output only the JSON object. Do not explain outside JSON, even when uncertain.
- If you are confused or blocked, return a final action that says what evidence is missing.
- If the user names a readable file, call read_file for that file before final.
- Use tools for evidence before claiming facts about this workspace.
- Create a checkpoint before write_file, replace_text, apply_patch, or any risky command.
- Keep commands focused and non-destructive.
- Prefer list_files before read_file in an unfamiliar workspace.
- Use final only when you have enough evidence or are blocked.
</agent_loop_contract>
"""
    return base + "\n\n" + loop_contract.strip()


def write_default_project_files(workspace: Path) -> list[Path]:
    whale_dir = workspace / ".whale"
    whale_dir.mkdir(parents=True, exist_ok=True)
    constitution_path = whale_dir / "constitution.json"
    config_path = whale_dir / "config.json"
    hooks_path = whale_dir / "hooks.json"
    written: list[Path] = []

    if not constitution_path.exists():
        constitution_path.write_text(
            json.dumps(DEFAULT_CONSTITUTION, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        written.append(constitution_path)
    if not config_path.exists():
        config = {
            "provider": "ollama",
            "model": "deepseek-r1:8b",
            "base_url": "http://localhost:11434/v1",
            "approval_policy": "never",
            "sandbox_mode": "workspace-write",
            "max_output_tokens": 512,
            "request_timeout_seconds": 120,
            "sessions_dir": "sessions",
            "reports_dir": "reports/whale",
        }
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written.append(config_path)
    if not hooks_path.exists():
        hooks = {
            "deny_commands": ["rm", "sudo", "chmod", "chown"],
            "allow_commands": ["pwd", "ls", "python3", "pytest", "rg", "git"],
            "notes": "Deny wins. This JSON file is the lightweight CodeWhale-style hook policy for local experiments.",
        }
        hooks_path.write_text(json.dumps(hooks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written.append(hooks_path)
    return written
