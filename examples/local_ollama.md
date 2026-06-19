# Local Ollama Example

Run the harness with a local DeepSeek model:

```bash
ollama pull deepseek-r1:8b
python -m harness.whale doctor --workspace .
python -m harness.whale agent --workspace . --max-turns 4 --max-output-tokens 768 \
  "Inspect the project, create a checkpoint, and explain the safest next change."
```

For deterministic smoke tests that do not require a model:

```bash
python -m harness.runner --tasks tasks/sample.jsonl --dry-run
python -m unittest discover -s tests
```

