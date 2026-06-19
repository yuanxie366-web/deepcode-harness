from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

from rich.console import Console

from harness.client import complete
from harness.runtime import build_agent_loop_prompt, build_system_prompt, write_default_project_files
from harness.session import SessionLog, utc_id
from harness.tools import dispatch_tool


console = Console()


JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)
JSON_OBJECT_RE = re.compile(r"\{.*?\}", re.S)


def load_project_config(workspace: Path) -> dict[str, object]:
    path = workspace / ".whale" / "config.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_markdown_report(
    report_dir: Path,
    run_id: str,
    provider: str,
    model: str,
    prompt: str,
    output: str,
    latency_ms: int,
    input_tokens: int | None,
    output_tokens: int | None,
) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    path = report_dir / f"{run_id}.md"
    lines = [
        f"# Whale Harness Run {run_id}",
        "",
        f"- Provider: `{provider}`",
        f"- Model: `{model}`",
        f"- Latency: {latency_ms} ms",
        f"- Tokens: input={input_tokens}, output={output_tokens}",
        "",
        "## Prompt",
        "",
        "```text",
        prompt,
        "```",
        "",
        "## Output",
        "",
        "```text",
        output,
        "```",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def parse_action(output: str) -> dict[str, object] | None:
    text = output.strip()
    candidates = [text]
    candidates.extend(JSON_FENCE_RE.findall(text))
    candidates.extend(match.group(0) for match in JSON_OBJECT_RE.finditer(text))
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and "action" in data:
            return data
    return None


def write_agent_report(
    report_dir: Path,
    run_id: str,
    provider: str,
    model: str,
    prompt: str,
    turns: list[dict[str, object]],
) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    path = report_dir / f"{run_id}-agent.md"
    lines = [
        f"# Whale Agent Run {run_id}",
        "",
        f"- Provider: `{provider}`",
        f"- Model: `{model}`",
        f"- Turns: {len(turns)}",
        "",
        "## Prompt",
        "",
        "```text",
        prompt,
        "```",
        "",
        "## Trace",
        "",
    ]
    for index, turn in enumerate(turns, start=1):
        lines.extend(
            [
                f"### Turn {index}",
                "",
                f"- Action: `{turn.get('action')}`",
                f"- Latency: {turn.get('latency_ms')} ms",
                f"- Tokens: input={turn.get('input_tokens')}, output={turn.get('output_tokens')}",
                "",
                "#### Model Output",
                "",
                "```text",
                str(turn.get("output") or ""),
                "```",
                "",
            ]
        )
        if "observation" in turn:
            lines.extend(
                [
                    "#### Observation",
                    "",
                    "```text",
                    str(turn.get("observation") or ""),
                    "```",
                    "",
                ]
            )
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def exec_once(args: argparse.Namespace) -> None:
    workspace = Path(args.workspace).resolve()
    config = load_project_config(workspace)
    provider = args.provider or str(config.get("provider") or "ollama")
    model = args.model or str(config.get("model") or "deepseek-r1:8b")
    base_url = args.base_url or config.get("base_url")
    max_output_tokens = args.max_output_tokens or int(config.get("max_output_tokens") or 512)
    session_root = workspace / str(config.get("sessions_dir") or "sessions")
    report_root = workspace / str(config.get("reports_dir") or "reports/whale")
    run_id = utc_id()
    session = SessionLog(session_root, session_id=run_id)

    messages = [
        {"role": "system", "content": build_system_prompt(workspace, append=args.append_system_prompt or "")},
        {"role": "user", "content": args.prompt},
    ]

    session.append("request", {"provider": provider, "model": model, "prompt": args.prompt})
    started = time.perf_counter()
    output, input_tokens, output_tokens, resolved = complete(
        provider=provider,
        model=model,
        base_url=str(base_url) if base_url else None,
        messages=messages,
        temperature=args.temperature,
        max_output_tokens=max_output_tokens,
    )
    latency_ms = int((time.perf_counter() - started) * 1000)
    session.append(
        "response",
        {
            "provider": resolved.provider,
            "model": resolved.model,
            "latency_ms": latency_ms,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "output": output,
        },
    )
    report = write_markdown_report(
        report_root,
        run_id,
        resolved.provider,
        resolved.model,
        args.prompt,
        output,
        latency_ms,
        input_tokens,
        output_tokens,
    )
    console.print(output)
    console.print(f"\n[dim]Session: {session.path}[/dim]")
    console.print(f"[dim]Report: {report}[/dim]")


def agent_loop(args: argparse.Namespace) -> None:
    workspace = Path(args.workspace).resolve()
    config = load_project_config(workspace)
    provider = args.provider or str(config.get("provider") or "ollama")
    model = args.model or str(config.get("model") or "deepseek-r1:8b")
    base_url = args.base_url or config.get("base_url")
    max_output_tokens = args.max_output_tokens or int(config.get("max_output_tokens") or 512)
    max_turns = args.max_turns or 4
    session_root = workspace / str(config.get("sessions_dir") or "sessions")
    report_root = workspace / str(config.get("reports_dir") or "reports/whale")
    run_id = utc_id()
    session = SessionLog(session_root, session_id=run_id)
    turns: list[dict[str, object]] = []

    messages = [
        {"role": "system", "content": build_agent_loop_prompt(workspace, append=args.append_system_prompt or "")},
        {"role": "user", "content": args.prompt},
    ]
    session.append(
        "agent_request",
        {"provider": provider, "model": model, "prompt": args.prompt, "max_turns": max_turns},
    )

    resolved_provider = provider
    resolved_model = model
    final_answer = ""
    for turn_index in range(1, max_turns + 1):
        started = time.perf_counter()
        output, input_tokens, output_tokens, resolved = complete(
            provider=provider,
            model=model,
            base_url=str(base_url) if base_url else None,
            messages=messages,
            response_format={"type": "json_object"},
            temperature=args.temperature,
            max_output_tokens=max_output_tokens,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        resolved_provider = resolved.provider
        resolved_model = resolved.model
        action_obj = parse_action(output)
        action = str(action_obj.get("action")) if action_obj else "raw"
        args_obj = action_obj.get("args") if action_obj else {}
        if not isinstance(args_obj, dict):
            args_obj = {}
        turn: dict[str, object] = {
            "turn": turn_index,
            "action": action,
            "latency_ms": latency_ms,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "output": output,
        }

        if action == "final":
            final_answer = str(args_obj.get("answer") or output)
            turns.append(turn)
            session.append("agent_turn", turn)
            break
        if action in {
            "list_files",
            "read_file",
            "run_command",
            "write_file",
            "replace_text",
            "apply_patch",
            "checkpoint",
            "list_checkpoints",
            "rollback",
        }:
            try:
                observation = dispatch_tool(action, args_obj, workspace=str(workspace))
            except Exception as exc:
                observation = f"TOOL_ERROR: {type(exc).__name__}: {exc}"
            turn["observation"] = observation
            turns.append(turn)
            session.append("agent_turn", turn)
            messages.append({"role": "assistant", "content": output})
            messages.append(
                {
                    "role": "user",
                    "content": "Observation from harness tool:\n"
                    + observation
                    + "\n\nContinue with exactly one JSON action.",
                }
            )
            continue

        final_answer = output
        turns.append(turn)
        session.append("agent_turn", turn)
        break

    if not final_answer:
        final_answer = "Agent stopped after max_turns without a final answer."
        session.append("agent_stopped", {"reason": "max_turns"})

    report = write_agent_report(report_root, run_id, resolved_provider, resolved_model, args.prompt, turns)
    session.append("agent_final", {"answer": final_answer, "report": str(report)})
    console.print(final_answer)
    console.print(f"\n[dim]Session: {session.path}[/dim]")
    console.print(f"[dim]Report: {report}[/dim]")


def doctor(args: argparse.Namespace) -> None:
    workspace = Path(args.workspace).resolve()
    written = write_default_project_files(workspace)
    config = load_project_config(workspace)
    console.print("Whale Harness doctor")
    console.print(f"- Workspace: {workspace}")
    console.print(f"- Provider: {config.get('provider', 'ollama')}")
    console.print(f"- Model: {config.get('model', 'deepseek-r1:8b')}")
    console.print(f"- Project files created: {len(written)}")
    for path in written:
        console.print(f"  - {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="CodeWhale-inspired headless DeepSeek harness.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor_parser = subparsers.add_parser("doctor", help="Create/check .whale project harness files.")
    doctor_parser.add_argument("--workspace", default=".")
    doctor_parser.set_defaults(func=doctor)

    exec_parser = subparsers.add_parser("exec", help="Run one headless model turn and persist evidence.")
    exec_parser.add_argument("prompt")
    exec_parser.add_argument("--workspace", default=".")
    exec_parser.add_argument("--provider", default=None)
    exec_parser.add_argument("--model", default=None)
    exec_parser.add_argument("--base-url", default=None)
    exec_parser.add_argument("--temperature", type=float, default=None)
    exec_parser.add_argument("--max-output-tokens", type=int, default=None)
    exec_parser.add_argument("--append-system-prompt", default="")
    exec_parser.set_defaults(func=exec_once)

    agent_parser = subparsers.add_parser("agent", help="Run a Claude Code-style tool loop.")
    agent_parser.add_argument("prompt")
    agent_parser.add_argument("--workspace", default=".")
    agent_parser.add_argument("--provider", default=None)
    agent_parser.add_argument("--model", default=None)
    agent_parser.add_argument("--base-url", default=None)
    agent_parser.add_argument("--temperature", type=float, default=None)
    agent_parser.add_argument("--max-output-tokens", type=int, default=None)
    agent_parser.add_argument("--max-turns", type=int, default=4)
    agent_parser.add_argument("--append-system-prompt", default="")
    agent_parser.set_defaults(func=agent_loop)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
