from __future__ import annotations

import os
import json
import urllib.request
from dataclasses import dataclass

from dotenv import load_dotenv
from openai import OpenAI


DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-chat"


@dataclass(frozen=True)
class DeepSeekConfig:
    api_key: str
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    provider: str = "deepseek"
    request_timeout_seconds: float = 120.0


@dataclass(frozen=True)
class ProviderPreset:
    name: str
    base_url: str
    api_key_env: str
    default_model: str


PROVIDERS = {
    "deepseek": ProviderPreset(
        name="deepseek",
        base_url=DEFAULT_BASE_URL,
        api_key_env="DEEPSEEK_API_KEY",
        default_model=DEFAULT_MODEL,
    ),
    "vllm": ProviderPreset(
        name="vllm",
        base_url="http://localhost:8000/v1",
        api_key_env="LOCAL_LLM_API_KEY",
        default_model="deepseek-ai/DeepSeek-R1-Distill-Qwen-7B",
    ),
    "sglang": ProviderPreset(
        name="sglang",
        base_url="http://localhost:30000/v1",
        api_key_env="LOCAL_LLM_API_KEY",
        default_model="deepseek-ai/DeepSeek-R1-Distill-Qwen-7B",
    ),
    "ollama": ProviderPreset(
        name="ollama",
        base_url="http://localhost:11434/v1",
        api_key_env="LOCAL_LLM_API_KEY",
        default_model="deepseek-r1:8b",
    ),
}


def load_config(
    provider: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    request_timeout_seconds: float | None = None,
) -> DeepSeekConfig:
    load_dotenv()
    provider_name = (provider or os.environ.get("DEEPSEEK_PROVIDER") or "deepseek").strip()
    if provider_name not in PROVIDERS:
        known = ", ".join(sorted(PROVIDERS))
        raise RuntimeError(f"Unknown provider {provider_name!r}. Supported providers: {known}.")

    preset = PROVIDERS[provider_name]
    api_key = os.environ.get(preset.api_key_env, "").strip()
    if provider_name in {"vllm", "sglang", "ollama"} and not api_key:
        api_key = "local"
    if not api_key:
        raise RuntimeError(f"{preset.api_key_env} is missing. Set it in .env or use --dry-run.")
    return DeepSeekConfig(
        api_key=api_key,
        base_url=(base_url or os.environ.get("DEEPSEEK_BASE_URL") or preset.base_url).strip(),
        model=(model or os.environ.get("DEEPSEEK_MODEL") or preset.default_model).strip(),
        provider=provider_name,
        request_timeout_seconds=float(
            request_timeout_seconds or os.environ.get("DEEPSEEK_REQUEST_TIMEOUT_SECONDS") or 120
        ),
    )


def create_client(config: DeepSeekConfig) -> OpenAI:
    return OpenAI(api_key=config.api_key, base_url=config.base_url)


def chat(
    client: OpenAI,
    messages: list[dict[str, str]],
    model: str,
    response_format: dict[str, str] | None = None,
    temperature: float | None = None,
) -> tuple[str, int | None, int | None]:
    kwargs = {}
    if response_format:
        kwargs["response_format"] = response_format
    if temperature is not None:
        kwargs["temperature"] = temperature

    response = client.chat.completions.create(
        model=model,
        messages=messages,
        **kwargs,
    )
    message = response.choices[0].message
    usage = response.usage
    return (
        message.content or "",
        getattr(usage, "prompt_tokens", None),
        getattr(usage, "completion_tokens", None),
    )


def ollama_chat(
    config: DeepSeekConfig,
    messages: list[dict[str, str]],
    model: str,
    response_format: dict[str, str] | None = None,
    temperature: float | None = None,
    max_output_tokens: int | None = None,
) -> tuple[str, int | None, int | None]:
    payload: dict[str, object] = {
        "model": model,
        "messages": messages,
        "stream": False,
    }
    options: dict[str, object] = {}
    if temperature is not None:
        options["temperature"] = temperature
    if max_output_tokens is not None:
        options["num_predict"] = max_output_tokens
    if options:
        payload["options"] = options
    if response_format and response_format.get("type") == "json_object":
        payload["format"] = "json"

    base_url = config.base_url.removesuffix("/v1").rstrip("/")
    request = urllib.request.Request(
        f"{base_url}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=config.request_timeout_seconds) as response:
        data = json.loads(response.read().decode("utf-8"))

    message = data.get("message") or {}
    content = message.get("content") or message.get("thinking") or message.get("reasoning") or ""
    prompt_tokens = data.get("prompt_eval_count")
    output_tokens = data.get("eval_count")
    return content, prompt_tokens, output_tokens


def complete(
    provider: str,
    model: str | None,
    messages: list[dict[str, str]],
    base_url: str | None = None,
    response_format: dict[str, str] | None = None,
    temperature: float | None = None,
    max_output_tokens: int | None = None,
    request_timeout_seconds: float | None = None,
) -> tuple[str, int | None, int | None, DeepSeekConfig]:
    config = load_config(
        provider=provider,
        model=model,
        base_url=base_url,
        request_timeout_seconds=request_timeout_seconds,
    )
    active_model = model or config.model
    if config.provider == "ollama":
        output, input_tokens, output_tokens = ollama_chat(
            config,
            messages,
            active_model,
            response_format=response_format,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        )
    else:
        client = create_client(config)
        output, input_tokens, output_tokens = chat(
            client,
            messages,
            active_model,
            response_format=response_format,
            temperature=temperature,
        )
    return output, input_tokens, output_tokens, config
