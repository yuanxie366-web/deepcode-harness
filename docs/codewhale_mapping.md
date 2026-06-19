# CodeWhale Mapping

This project is not a Rust TUI clone. It is a small Python harness that copies the useful runtime shape from CodeWhale and attaches it to local DeepSeek open weights.

## What Is Replicated

- Provider routing: `deepseek`, `ollama`, `vllm`, and `sglang`.
- Open-model first default: local `ollama` with `deepseek-r1:8b`.
- Headless execution: `python -m harness.whale exec ...`.
- Claude Code-style loop: `python -m harness.whale agent ...` asks the model for JSON actions, executes allowed tools, feeds observations back, and persists the trace.
- Durable sessions: JSONL rows under `sessions/`.
- Evidence reports: Markdown reports under `reports/whale/`.
- Project law: `.whale/constitution.json` and repo `AGENTS.md` are injected into the system prompt.
- Lightweight hooks: `.whale/hooks.json` records allow/deny command policy for the local tool surface.
- Write/edit tools: `write_file`, `replace_text`, and `apply_patch`.
- Checkpoint/rollback: `.whale/checkpoints/<id>/` stores file snapshots before risky changes.
- Large-codebase split: `python -m harness.codebase /path/to/repo`.

## What Is Deliberately Not Replicated

- TUI, hotkeys, sidebars, voice, and mobile/runtime APIs.
- OS-level sandbox backends such as Seatbelt, Landlock, bwrap, or seccomp.
- Side-git rollback.
- Concurrent sub-agents.
- MCP client/server mode.

Those are product-scale features. The current goal is a local, inspectable harness that can run on this MacBook Air.

## Local DeepSeek Core

The current practical core is:

```bash
ollama run deepseek-r1:8b
```

`deepseek-r1:8b` is a Q4_K_M GGUF model in Ollama. It is useful for reasoning-heavy code triage on consumer hardware, but it can be slow for repeated short coding tasks because it spends many tokens in thinking mode.

## Commands

```bash
python -m harness.whale doctor --workspace .
python -m harness.whale exec --workspace . --max-output-tokens 512 "拆解这个仓库，并给出第一轮验证命令"
python -m harness.whale agent --workspace . --max-turns 3 --max-output-tokens 512 "先查看文件，再说明这个 harness 的入口"
python -m harness.whale agent --workspace . --max-turns 4 --max-output-tokens 768 "创建 checkpoint，然后写 notes/demo.txt"
python -m harness.runner --provider ollama --model deepseek-r1:8b --tasks tasks/code_agent.jsonl --task-id repo_triage_001 --max-output-tokens 512
```
