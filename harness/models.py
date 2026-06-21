from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelProfile:
    name: str
    role: str
    model: str
    provider: str = "ollama"
    notes: str = ""


LOCAL_MODEL_PROFILES = [
    ModelProfile(
        name="reasoning-core",
        role="deep reasoning and explanation",
        model="deepseek-r1:8b",
        notes="Good reasoning core, but may emit long thinking text before JSON actions.",
    ),
    ModelProfile(
        name="tool-caller",
        role="JSON action loop and tool use",
        model="gemma3:4b",
        notes="Lightweight local model that follows compact JSON prompts more reliably in smoke tests.",
    ),
    ModelProfile(
        name="balanced-local",
        role="general local coding assistance",
        model="qwen3:8b",
        notes="Useful general model, but may also emit reasoning text before structured actions.",
    ),
]


def profile_by_name(name: str) -> ModelProfile | None:
    for profile in LOCAL_MODEL_PROFILES:
        if profile.name == name:
            return profile
    return None


def recommended_profile(installed_models: list[str], role: str = "tool-caller") -> ModelProfile | None:
    exact_role = [profile for profile in LOCAL_MODEL_PROFILES if profile.name == role or profile.role == role]
    candidates = exact_role or LOCAL_MODEL_PROFILES
    installed = set(installed_models)
    for profile in candidates:
        if profile.model in installed:
            return profile
    for profile in LOCAL_MODEL_PROFILES:
        if profile.model in installed:
            return profile
    return None
