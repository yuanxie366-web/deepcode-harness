from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


Expectation = Literal[
    "non_empty",
    "valid_json",
    "contains_code",
    "tool_call",
    "structured_analysis",
]


class Task(BaseModel):
    id: str
    category: str
    prompt: str
    expectation: Expectation = "non_empty"
    model: Optional[str] = None
    system: Optional[str] = None


class TaskResult(BaseModel):
    task_id: str
    category: str
    expectation: Expectation
    model: str
    passed: bool
    latency_ms: int
    output: str
    error: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None


class RunSummary(BaseModel):
    run_id: str
    model: str
    total: int
    passed: int
    failed: int
    pass_rate: float = Field(ge=0, le=1)
    results: list[TaskResult]
