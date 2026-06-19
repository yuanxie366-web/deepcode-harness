# DeepSeek Code Harness Architecture

This harness follows the useful part of CodeWhale's idea: the model is only one replaceable piece. The harness owns task contracts, tools, evidence, scoring, reports, and provider routing.

## Layers

1. Codebase index
   - Use `python -m harness.codebase /path/to/repo` before reading a large repository.
   - The index reports file counts, approximate code lines, top directories, extensions, and largest files.
   - This prevents the agent from trying to ingest a 510k-line codebase as one prompt.

2. Provider adapter
   - `deepseek` uses the hosted OpenAI-compatible DeepSeek API.
   - `vllm`, `sglang`, and `ollama` point to local OpenAI-compatible servers.
   - This is the slot where DeepSeek open weights are attached after a local inference server is running.

3. Task runner
   - Tasks live in JSONL.
   - Every task has a prompt, category, model override, and expectation.
   - The runner records output, latency, token counts, errors, and pass/fail checks.

4. Safe tools
   - `harness.tools` intentionally exposes only a tiny command allowlist.
   - Add tools slowly and keep every command auditable.

5. Reports
   - Markdown reports are written under `reports/runs/`.
   - Raw outputs stay attached to the exact task id for review.

## DeepSeek Open-Core Attachment

The practical path is:

1. Start with `--provider deepseek` to validate tasks and reporting cheaply.
2. Start a local server with a smaller DeepSeek distilled checkpoint through Ollama, vLLM, or SGLang.
3. Run the same task file with `--provider ollama`, `--provider vllm`, or `--provider sglang`.
4. Compare pass rate, latency, tool reliability, and JSON reliability.
5. Only then move to larger DeepSeek V3/R1 weights on Linux GPU infrastructure.

DeepSeek V3/R1 full weights are 671B-parameter MoE models. Treat the full model as infrastructure work, not a laptop install.

## Commands

```bash
python -m harness.runner --tasks tasks/code_agent.jsonl --dry-run
python -m harness.runner --provider deepseek --tasks tasks/code_agent.jsonl
python -m harness.runner --provider ollama --model deepseek-r1:7b --tasks tasks/code_agent.jsonl
python -m harness.runner --provider vllm --base-url http://localhost:8000/v1 --model deepseek-ai/DeepSeek-R1-Distill-Qwen-7B --tasks tasks/code_agent.jsonl
python -m harness.codebase /path/to/deepseek/source
```
