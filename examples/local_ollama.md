# Local Ollama Example

Run the harness with a local DeepSeek model:

```bash
ollama pull deepseek-r1:8b
python -m harness.whale doctor --workspace . --strict
python -m harness.whale agent --workspace . --max-turns 4 --max-output-tokens 768 \
  "Inspect the project, create a checkpoint, and explain the safest next change."
```

If a local reasoning model is too slow, lower `max-output-tokens` first. You can also set:

```bash
export DEEPSEEK_REQUEST_TIMEOUT_SECONDS=60
```

Expected `doctor` checks:

- `.whale project files`
- `git`
- `git repository`
- `ollama cli`
- `ollama server`
- `model deepseek-r1:8b`

For deterministic smoke tests that do not require a model:

```bash
python -m harness.runner --tasks tasks/sample.jsonl --dry-run
python -m unittest discover -s tests
```
