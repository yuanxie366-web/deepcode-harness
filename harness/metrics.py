from __future__ import annotations

import json
import re

from harness.schemas import Expectation


CODE_BLOCK_RE = re.compile(r"```|def |class |function |const |let |import ", re.I)
STRUCTURE_RE = re.compile(r"(原因|路径|步骤|风险|验证|方案|建议|1[.、]|2[.、]|3[.、])")


def check_expectation(output: str, expectation: Expectation) -> bool:
    text = output.strip()
    if expectation == "non_empty":
        return bool(text)
    if expectation == "valid_json":
        try:
            json.loads(text)
            return True
        except json.JSONDecodeError:
            return False
    if expectation == "contains_code":
        return bool(CODE_BLOCK_RE.search(text))
    if expectation == "tool_call":
        return "tool" in text.lower() or "function" in text.lower()
    if expectation == "structured_analysis":
        return bool(text) and len(STRUCTURE_RE.findall(text)) >= 2
    return False

