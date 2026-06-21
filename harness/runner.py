from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from rich.console import Console
from rich.table import Table

from harness.client import DEFAULT_MODEL, complete
from harness.metrics import check_expectation
from harness.schemas import RunSummary, Task, TaskResult


console = Console()


def load_tasks(path: Path) -> list[Task]:
    tasks: list[Task] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            tasks.append(Task.model_validate_json(line))
        except Exception as exc:
            raise ValueError(f"Invalid task at {path}:{line_no}: {exc}") from exc
    return tasks


def build_messages(task: Task) -> list[dict[str, str]]:
    system = task.system or "你是一个严谨的 AI 产品与工程实验助手。回答要具体、可验证、少空话。"
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": task.prompt},
    ]


def dry_run_output(task: Task) -> str:
    if task.expectation == "valid_json":
        return json.dumps({"task_id": task.id, "status": "dry_run"}, ensure_ascii=False)
    if task.expectation == "contains_code":
        return "```python\nprint('dry run')\n```"
    if task.expectation == "tool_call":
        return "The assistant should request a tool/function call for this task."
    if task.expectation == "structured_analysis":
        return "1. 原因：dry run。\n2. 验证路径：dry run。\n3. 建议：dry run。"
    return "dry run"


def run_task(
    task: Task,
    provider: str,
    model: str | None,
    base_url: str | None,
    dry_run: bool,
    temperature: float | None,
    max_output_tokens: int | None,
    request_timeout_seconds: float | None,
) -> TaskResult:
    started = time.perf_counter()
    output = ""
    error = None
    input_tokens = None
    output_tokens = None
    active_model = task.model or model

    try:
        if dry_run:
            output = dry_run_output(task)
        else:
            response_format = {"type": "json_object"} if task.expectation == "valid_json" else None
            output, input_tokens, output_tokens, config = complete(
                provider=provider,
                model=active_model,
                base_url=base_url,
                messages=build_messages(task),
                response_format=response_format,
                temperature=temperature,
                max_output_tokens=max_output_tokens,
                request_timeout_seconds=request_timeout_seconds,
            )
            active_model = active_model or config.model
    except Exception as exc:
        error = str(exc)

    latency_ms = int((time.perf_counter() - started) * 1000)
    passed = error is None and check_expectation(output, task.expectation)
    return TaskResult(
        task_id=task.id,
        category=task.category,
        expectation=task.expectation,
        model=active_model or DEFAULT_MODEL,
        passed=passed,
        latency_ms=latency_ms,
        output=output,
        error=error,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )


def write_report(summary: RunSummary, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = out_dir / f"{summary.run_id}.md"
    lines = [
        f"# DeepSeek Harness Run {summary.run_id}",
        "",
        f"- Model: `{summary.model}`",
        f"- Total: {summary.total}",
        f"- Passed: {summary.passed}",
        f"- Failed: {summary.failed}",
        f"- Pass rate: {summary.pass_rate:.1%}",
        "",
        "## Results",
        "",
    ]
    for result in summary.results:
        status = "PASS" if result.passed else "FAIL"
        lines.extend(
            [
                f"### {result.task_id} [{status}]",
                "",
                f"- Category: `{result.category}`",
                f"- Expectation: `{result.expectation}`",
                f"- Latency: {result.latency_ms} ms",
                f"- Tokens: input={result.input_tokens}, output={result.output_tokens}",
                "",
                "```text",
                result.error or result.output,
                "```",
                "",
            ]
        )
    report_path.write_text("\n".join(lines), encoding="utf-8")
    return report_path


def print_table(summary: RunSummary) -> None:
    table = Table(title=f"DeepSeek Harness {summary.run_id}")
    table.add_column("Task")
    table.add_column("Category")
    table.add_column("Pass")
    table.add_column("Latency")
    for result in summary.results:
        table.add_row(
            result.task_id,
            result.category,
            "yes" if result.passed else "no",
            f"{result.latency_ms} ms",
        )
    console.print(table)
    console.print(f"Pass rate: {summary.pass_rate:.1%}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run DeepSeek harness tasks.")
    parser.add_argument("--tasks", default="tasks/sample.jsonl")
    parser.add_argument("--task-id", action="append", default=[])
    parser.add_argument("--provider", default="deepseek")
    parser.add_argument("--model", default=None)
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument("--max-output-tokens", type=int, default=512)
    parser.add_argument("--request-timeout-seconds", type=float, default=120)
    parser.add_argument("--out", default="reports/runs")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    tasks = load_tasks(Path(args.tasks))
    if args.task_id:
        wanted = set(args.task_id)
        tasks = [task for task in tasks if task.id in wanted]
        missing = wanted - {task.id for task in tasks}
        if missing:
            raise ValueError(f"Unknown task id(s): {', '.join(sorted(missing))}")
    results = [
        run_task(
            task,
            provider=args.provider,
            model=args.model,
            base_url=args.base_url,
            dry_run=args.dry_run,
            temperature=args.temperature,
            max_output_tokens=args.max_output_tokens,
            request_timeout_seconds=args.request_timeout_seconds,
        )
        for task in tasks
    ]
    passed = sum(1 for result in results if result.passed)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    summary = RunSummary(
        run_id=run_id,
        model=args.model or (results[0].model if results else DEFAULT_MODEL),
        total=len(results),
        passed=passed,
        failed=len(results) - passed,
        pass_rate=passed / len(results) if results else 0,
        results=results,
    )
    report = write_report(summary, Path(args.out))
    print_table(summary)
    console.print(f"Report: {report}")


if __name__ == "__main__":
    main()
