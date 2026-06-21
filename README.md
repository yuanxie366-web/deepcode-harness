# DeepCode Harness

> A local Claude Code-style coding-agent harness powered by open DeepSeek models.

DeepCode Harness is a small, inspectable agent runtime for developers who want the shape of a modern coding agent without tying the whole system to a closed model.

It gives an open model a disciplined shell:

- provider routing for `ollama`, `deepseek`, `vllm`, and `sglang`
- a Claude Code-style JSON action loop
- safe tool dispatch for reading files, running allowed commands, writing files, and applying patches
- project rules through `.whale/constitution.json`
- hooks-style allow/deny command policy through `.whale/hooks.json`
- checkpoint and rollback before risky edits
- durable JSONL sessions and Markdown evidence reports
- task-based model evaluation for coding, JSON, tool use, and repo triage

The default local core is `deepseek-r1:8b` through Ollama.

## Why

Most coding agents mix three concerns together:

1. model reasoning
2. tool execution
3. safety, evidence, and rollback

DeepCode Harness keeps those concerns separate. The model can be replaced; the harness owns the rules, tools, checkpoints, reports, and session history.

## Quick Start

```bash
git clone https://github.com/yuanxie366-web/deepcode-harness.git
cd deepcode-harness

python3 -m venv .venv
source .venv/bin/activate
pip install -e .

python -m harness.runner --tasks tasks/sample.jsonl --dry-run
python -m harness.whale doctor --workspace . --strict
```

## Run With Local DeepSeek

Install Ollama, then pull the open DeepSeek model:

```bash
ollama pull deepseek-r1:8b
```

Run one Claude Code-style agent loop:

```bash
python -m harness.whale doctor --workspace . --strict
python -m harness.whale agent --workspace . --profile tool-caller --max-turns 4 --max-output-tokens 512 \
  "Inspect this repository, create a checkpoint, and explain the safest first improvement."
```

`doctor` checks the local harness files, Git, Ollama, the Ollama HTTP server, and whether the configured DeepSeek model is installed.

Local model profiles:

- `reasoning-core`: `deepseek-r1:8b` for reasoning-heavy analysis.
- `tool-caller`: `gemma3:4b` for compact JSON actions in the harness loop.
- `balanced-local`: `qwen3:8b` for general local coding assistance.

The default config keeps DeepSeek as the open reasoning core, while `--profile tool-caller` is recommended for the stricter JSON tool loop.

Run a focused benchmark task:

```bash
python -m harness.runner \
  --provider ollama \
  --model gemma3:4b \
  --tasks tasks/code_agent.jsonl \
  --task-id repo_triage_001 \
  --max-output-tokens 512 \
  --request-timeout-seconds 120
```

## Run With Hosted DeepSeek

```bash
cp .env.example .env
# set DEEPSEEK_API_KEY in .env
python -m harness.runner --provider deepseek --model deepseek-chat --tasks tasks/sample.jsonl
```

## Agent Actions

The agent loop asks the model for exactly one JSON action at a time:

```json
{"thought":"inspect first","action":"list_files","args":{"root":"."}}
```

Supported actions:

- `list_files`
- `read_file`
- `run_command`
- `write_file`
- `replace_text`
- `apply_patch`
- `checkpoint`
- `list_checkpoints`
- `rollback`
- `final`

The tool runtime enforces workspace boundaries and command policy. Destructive commands are denied by default.

## Checkpoint And Rollback

Before edits, ask the agent to create a checkpoint:

```bash
python -m harness.whale agent --workspace . --max-turns 4 \
  "Create a checkpoint, then write notes/demo.txt with a short project summary."
```

If something goes wrong:

```bash
python - <<'PY'
from harness.tools import dispatch_tool
print(dispatch_tool("rollback", {"checkpoint": "latest"}, workspace="."))
PY
```

## Codebase Indexing

For large repositories:

```bash
python -m harness.codebase /path/to/repo
```

This creates a lightweight index with file counts, language distribution, top directories, and large files before asking the model to reason about the codebase.

## Project Layout

```text
deepcode-harness/
├─ .whale/                 # project rules and hook policy
├─ harness/
│  ├─ whale.py             # headless agent loop
│  ├─ client.py            # provider adapters
│  ├─ tools.py             # tool runtime and policy gates
│  ├─ checkpoint.py        # checkpoint and rollback
│  ├─ runtime.py           # system prompt and constitution loading
│  └─ runner.py            # benchmark runner
├─ tasks/                  # JSONL benchmark tasks
├─ examples/
├─ docs/
└─ tests/
```

## What This Is Not

This is not a reverse-engineered Claude Code implementation.

It is a clean-room, open-model harness inspired by the public shape of coding agents: headless execution, tool use, hooks, settings, sessions, and evidence.

## Demo

Open `showcase.html` locally for a visual overview.

## Development

```bash
python -m unittest discover -s tests
python -m compileall harness
python -m harness.runner --tasks tasks/sample.jsonl --dry-run
```

## Roadmap

- richer patch editing and multi-file plans
- a small terminal UI
- provider comparison reports
- MCP-style tool loading
- sub-agent roles for explore, implement, and review
- better controls for reasoning-heavy local models

## License

MIT
