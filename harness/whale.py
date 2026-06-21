from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from rich.console import Console

from harness.client import complete
from harness.models import LOCAL_MODEL_PROFILES, profile_by_name, recommended_profile
from harness.runtime import build_agent_loop_prompt, build_system_prompt, write_default_project_files
from harness.session import SessionLog, utc_id
from harness.tools import dispatch_tool


console = Console()


JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)
FILE_REF_RE = re.compile(r"(?<![\w./-])[\w./-]+\.(?:md|txt|py|json|toml|ya?ml|html|css|js)(?![\w./-])", re.I)


def load_project_config(workspace: Path) -> dict[str, object]:
    path = workspace / ".whale" / "config.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def ollama_api_base(base_url: object | None) -> str:
    text = str(base_url or "http://localhost:11434/v1").strip()
    return text.removesuffix("/v1").rstrip("/")


def fetch_ollama_models(base_url: object | None, timeout: float = 2.0) -> tuple[list[str], str | None]:
    url = f"{ollama_api_base(base_url)}/api/tags"
    request = urllib.request.Request(url, method="GET")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
        return [], str(exc)
    models = data.get("models") or []
    names = []
    for item in models:
        if isinstance(item, dict):
            name = item.get("name") or item.get("model")
            if isinstance(name, str):
                names.append(name)
    return sorted(names), None


def check_status(ok: bool, label: str, detail: str) -> dict[str, object]:
    return {"ok": ok, "label": label, "detail": detail}


def collect_doctor_checks(workspace: Path, config: dict[str, object]) -> list[dict[str, object]]:
    provider = str(config.get("provider") or "ollama")
    model = str(config.get("model") or "deepseek-r1:8b")
    checks: list[dict[str, object]] = []

    whale_dir = workspace / ".whale"
    checks.append(check_status(whale_dir.exists(), ".whale project files", str(whale_dir)))
    checks.append(check_status(shutil.which("git") is not None, "git", "required for patches and checkpoints"))
    checks.append(check_status((workspace / ".git").exists(), "git repository", "recommended for clean diffs"))

    if provider == "ollama":
        ollama_path = shutil.which("ollama")
        checks.append(check_status(ollama_path is not None, "ollama cli", ollama_path or "install Ollama first"))
        names, error = fetch_ollama_models(config.get("base_url"))
        checks.append(
            check_status(
                error is None,
                "ollama server",
                ollama_api_base(config.get("base_url")) if error is None else error,
            )
        )
        checks.append(
            check_status(
                model in names,
                f"model {model}",
                "installed" if model in names else f"run: ollama pull {model}",
            )
        )
        recommended = recommended_profile(names, role="tool-caller")
        if recommended:
            checks.append(
                check_status(
                    True,
                    "recommended tool profile",
                    f"{recommended.name} -> {recommended.model}",
                )
            )
    elif provider == "deepseek":
        api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        checks.append(check_status(bool(api_key), "DEEPSEEK_API_KEY", "set" if api_key else "missing"))
    else:
        checks.append(check_status(True, f"provider {provider}", "custom OpenAI-compatible endpoint"))

    return checks


def resolve_model_profile(args: argparse.Namespace, config: dict[str, object]) -> tuple[str, str]:
    provider = args.provider or str(config.get("provider") or "ollama")
    model = args.model or str(config.get("model") or "deepseek-r1:8b")
    profile_name = getattr(args, "profile", None)
    if profile_name:
        profile = profile_by_name(profile_name)
        if profile is None:
            known = ", ".join(profile.name for profile in LOCAL_MODEL_PROFILES)
            raise SystemExit(f"Unknown model profile {profile_name!r}. Known profiles: {known}.")
        provider = args.provider or profile.provider
        model = args.model or profile.model
    return provider, model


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
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            data, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            candidates.append(json.dumps(data))
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and "action" in data:
            return data
    return None


def infer_read_only_action(prompt: str, raw_output: str) -> dict[str, object] | None:
    text = raw_output.lower()
    if "read_file" not in text and "read " not in text and "读取" not in raw_output:
        return None
    for match in FILE_REF_RE.finditer(prompt):
        path = match.group(0).lstrip("./")
        if path:
            return {"thought": "read named file for evidence", "action": "read_file", "args": {"path": path}}
    return None


def repair_action_output(
    provider: str,
    model: str,
    base_url: object | None,
    prompt: str,
    raw_output: str,
    temperature: float | None,
    request_timeout_seconds: float,
) -> tuple[dict[str, object] | None, str, int | None, int | None]:
    repair_messages = [
        {
            "role": "system",
            "content": (
                "Convert the previous model output into exactly one JSON action object. "
                "Return no markdown and no explanation. Valid actions are list_files, "
                "read_file, run_command, checkpoint, write_file, replace_text, apply_patch, "
                "list_checkpoints, rollback, and final."
            ),
        },
        {
            "role": "user",
            "content": (
                "Original user request:\n"
                + prompt
                + "\n\nPrevious model output:\n"
                + raw_output[:4000]
                + "\n\nReturn exactly one JSON action object now."
            ),
        },
    ]
    repaired, input_tokens, output_tokens, _ = complete(
        provider=provider,
        model=model,
        base_url=str(base_url) if base_url else None,
        messages=repair_messages,
        response_format={"type": "json_object"},
        temperature=temperature,
        max_output_tokens=256,
        request_timeout_seconds=request_timeout_seconds,
    )
    return parse_action(repaired), repaired, input_tokens, output_tokens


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
    provider, model = resolve_model_profile(args, config)
    base_url = args.base_url or config.get("base_url")
    max_output_tokens = args.max_output_tokens or int(config.get("max_output_tokens") or 512)
    request_timeout_seconds = float(config.get("request_timeout_seconds") or 120)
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
        request_timeout_seconds=request_timeout_seconds,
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
    provider, model = resolve_model_profile(args, config)
    base_url = args.base_url or config.get("base_url")
    max_output_tokens = args.max_output_tokens or int(config.get("max_output_tokens") or 512)
    request_timeout_seconds = float(config.get("request_timeout_seconds") or 120)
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
            request_timeout_seconds=request_timeout_seconds,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        resolved_provider = resolved.provider
        resolved_model = resolved.model
        action_obj = parse_action(output)
        repair_output = ""
        if action_obj is None:
            try:
                repaired_obj, repaired_output, repair_input_tokens, repair_output_tokens = repair_action_output(
                    provider=provider,
                    model=model,
                    base_url=base_url,
                    prompt=args.prompt,
                    raw_output=output,
                    temperature=args.temperature,
                    request_timeout_seconds=request_timeout_seconds,
                )
            except Exception as exc:
                repaired_obj = None
                repaired_output = f"REPAIR_ERROR: {type(exc).__name__}: {exc}"
                repair_input_tokens = None
                repair_output_tokens = None
            if repaired_obj is not None:
                repair_output = repaired_output
                action_obj = repaired_obj
                input_tokens = repair_input_tokens
                output_tokens = repair_output_tokens
                output = repaired_output
            else:
                action_obj = infer_read_only_action(args.prompt, output + "\n" + repaired_output)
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
        if repair_output:
            turn["repaired"] = True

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
    provider = str(config.get("provider") or "ollama")
    model = str(config.get("model") or "deepseek-r1:8b")
    checks = collect_doctor_checks(workspace, config)
    console.print("Whale Harness doctor")
    console.print(f"- Workspace: {workspace}")
    console.print(f"- Provider: {provider}")
    console.print(f"- Model: {model}")
    console.print(f"- Project files created: {len(written)}")
    for path in written:
        console.print(f"  - {path}")
    console.print("\nChecks")
    for check in checks:
        marker = "[green]ok[/green]" if check["ok"] else "[red]fail[/red]"
        console.print(f"- {marker} {check['label']}: {check['detail']}")
    console.print("\nLocal model profiles")
    for profile in LOCAL_MODEL_PROFILES:
        console.print(f"- {profile.name}: {profile.model} ({profile.role})")

    failed = [check for check in checks if not check["ok"]]
    if failed and args.strict:
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="CodeWhale-inspired headless DeepSeek harness.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor_parser = subparsers.add_parser("doctor", help="Create/check .whale project harness files.")
    doctor_parser.add_argument("--workspace", default=".")
    doctor_parser.add_argument("--strict", action="store_true", help="Exit non-zero when a required check fails.")
    doctor_parser.set_defaults(func=doctor)

    exec_parser = subparsers.add_parser("exec", help="Run one headless model turn and persist evidence.")
    exec_parser.add_argument("prompt")
    exec_parser.add_argument("--workspace", default=".")
    exec_parser.add_argument("--provider", default=None)
    exec_parser.add_argument("--model", default=None)
    exec_parser.add_argument("--profile", default=None, help="Use a named local model profile.")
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
    agent_parser.add_argument("--profile", default=None, help="Use a named local model profile.")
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
