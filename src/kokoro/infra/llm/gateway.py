"""OpenAI-compatible and Azure OpenAI request gateway.

The interface comes from HAI 041. Kokoro adds retries, deterministic provider
selection, and an observer hook so every request can join a trajectory.
"""

from __future__ import annotations

import json
import os
import random
import ssl
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

from ..env import load_env_file, redact_value

DEFAULT_MODEL = "gpt-5.5"
DEFAULT_AZURE_API_VERSION = "2025-04-01-preview"
DEFAULT_TIMEOUT_SEC = 300.0
DEFAULT_MAX_TOKENS = 16_000


@dataclass(frozen=True, slots=True)
class LLMRequest:
    messages: list[dict[str, Any]]
    model: str = DEFAULT_MODEL
    max_tokens: int = DEFAULT_MAX_TOKENS
    temperature: float | None = 0.0
    response_format: dict[str, Any] | None = None
    extra_body: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_prompt(cls, prompt: str, *, system: str | None = None, model: str = DEFAULT_MODEL, max_tokens: int = DEFAULT_MAX_TOKENS, temperature: float | None = 0.0, response_format: dict[str, Any] | None = None, metadata: dict[str, Any] | None = None) -> "LLMRequest":
        messages: list[dict[str, Any]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        return cls(messages, model, max_tokens, temperature, response_format, metadata=metadata or {})

    def to_body(self) -> dict[str, Any]:
        body: dict[str, Any] = {"model": self.model, "messages": self.messages, "max_tokens": self.max_tokens}
        if self.temperature is not None:
            body["temperature"] = self.temperature
        if self.response_format is not None:
            body["response_format"] = self.response_format
        body.update(self.extra_body)
        return body


@dataclass(frozen=True, slots=True)
class ProviderConfig:
    name: str
    model: str = DEFAULT_MODEL
    api_key: str = ""
    base_url: str = ""
    weight: int = 1
    azure_api_version: str | None = None
    azure_deployment: str | None = None
    timeout_sec: float = DEFAULT_TIMEOUT_SEC
    verify_ssl: bool = True
    optional: bool = False
    headers: dict[str, str] = field(default_factory=dict)

    def redacted_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["api_key"] = redact_value("api_key", self.api_key)
        value["headers"] = {key: redact_value(key, item) for key, item in self.headers.items()}
        return value


@dataclass(frozen=True, slots=True)
class LLMResponse:
    ok: bool
    provider: str
    model: str
    response_text: str = ""
    content: Any = None
    reasoning_content: str | None = None
    usage: dict[str, Any] | None = None
    raw_response: dict[str, Any] | None = None
    error: str = ""
    status_code: int | None = None
    started_at: str = ""
    elapsed_sec: float = 0.0
    attempts: int = 1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


Observer = Callable[[str, dict[str, Any]], None]


def _split_env_names(value: Any, fallback: Iterable[str]) -> list[str]:
    if isinstance(value, str) and value.strip():
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, list):
        return [str(part).strip() for part in value if str(part).strip()]
    return list(fallback)


def _env_first(names: Iterable[str]) -> str:
    return next((os.environ[name] for name in names if os.environ.get(name)), "")


def _is_azure(provider: ProviderConfig) -> bool:
    return provider.name.lower() == "azure" or "openai.azure.com" in provider.base_url.lower()


def provider_from_spec(spec: dict[str, Any], *, default_model: str = DEFAULT_MODEL) -> ProviderConfig | None:
    name = str(spec.get("name") or spec.get("provider") or "").strip()
    model = str(spec.get("model") or default_model).strip()
    optional = bool(spec.get("optional", False))
    base_url = str(spec.get("base_url") or "").strip()
    lowered = name.lower()
    if not base_url:
        if lowered == "azure":
            base_url = os.environ.get("AZURE_OPENAI_ENDPOINT", "")
        elif lowered == "qgenie":
            base_url = os.environ.get("QGENIE_API_ENDPOINT", "")
        else:
            base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
    if not name:
        host = urlparse(base_url).netloc.lower()
        name = "azure" if "openai.azure.com" in host else ("qgenie" if "qgenie" in host else host or "openai")
    defaults = ["AZURE_OPENAI_API_KEY"] if name.lower() == "azure" else (["QGENIE_API_KEY", "OPENAI_API_KEY"] if name.lower() == "qgenie" else ["OPENAI_API_KEY"])
    api_key = str(spec.get("api_key") or _env_first(_split_env_names(spec.get("api_key_env"), defaults))).strip()
    if not base_url or not api_key:
        if optional:
            return None
        raise RuntimeError(f"missing {'base URL' if not base_url else 'API key'} for provider={name}")
    weight = int(spec.get("weight", 1))
    if weight <= 0:
        raise ValueError(f"provider {name} has invalid weight {weight}")
    deployment = str(spec.get("azure_deployment") or os.environ.get("AZURE_OPENAI_DEPLOYMENT") or model.removeprefix("azure::"))
    return ProviderConfig(name=name, model=model, api_key=api_key, base_url=base_url, weight=weight, azure_api_version=str(spec.get("azure_api_version") or os.environ.get("AZURE_OPENAI_API_VERSION") or DEFAULT_AZURE_API_VERSION), azure_deployment=deployment, timeout_sec=float(spec.get("timeout_sec", spec.get("timeout", DEFAULT_TIMEOUT_SEC))), verify_ssl=str(spec.get("verify_ssl", True)).lower() not in {"0", "false", "no", "off"}, optional=optional, headers={str(key): str(value) for key, value in dict(spec.get("headers") or {}).items()})


def _automatic_specs(model: str) -> list[dict[str, Any]]:
    return [
        {"name": "azure", "model": model, "api_key_env": "AZURE_OPENAI_API_KEY", "weight": 8, "optional": True},
        {"name": "openai", "model": os.environ.get("OPENAI_MODEL") or model, "api_key_env": "OPENAI_API_KEY", "weight": 1, "optional": True},
        {"name": "qgenie", "model": model, "api_key_env": "QGENIE_API_KEY", "weight": 1, "optional": True},
    ]


def load_provider_pool(provider_pool_json: str | Path | None = None, *, model: str = DEFAULT_MODEL, env_file: str | Path | None = None) -> list[ProviderConfig]:
    if env_file is not None:
        load_env_file(env_file)
    raw: str | None = None
    source = provider_pool_json or os.environ.get("KOKORO_LLM_PROVIDER_POOL_JSON")
    if source:
        candidate = str(source)
        raw = candidate if candidate.lstrip().startswith(("{", "[")) else Path(candidate).read_text(encoding="utf-8")
    data = json.loads(raw) if raw else _automatic_specs(model)
    if isinstance(data, dict):
        data = data.get("providers", data.get("provider_pool"))
    if not isinstance(data, list):
        raise ValueError("provider pool must be a list or an object containing providers")
    providers = [provider for item in data if (provider := provider_from_spec(dict(item), default_model=model)) is not None]
    if not providers:
        raise RuntimeError("no usable LLM provider configured")
    return providers


def resolve_provider(*, provider: str = "auto", model: str = DEFAULT_MODEL, env_file: str | Path | None = None, provider_pool_json: str | Path | None = None) -> ProviderConfig:
    providers = load_provider_pool(provider_pool_json, model=model, env_file=env_file)
    if provider.lower() != "auto":
        match = next((item for item in providers if item.name.lower() == provider.lower()), None)
        return match or provider_from_spec({"name": provider, "model": model}, default_model=model)  # type: ignore[return-value]
    if os.environ.get("KOKORO_LLM_WEIGHTED_AUTO") == "1":
        return random.choices(providers, weights=[item.weight for item in providers], k=1)[0]
    return providers[0]


def _url_headers(provider: ProviderConfig) -> tuple[str, dict[str, str]]:
    base = provider.base_url.rstrip("/")
    if _is_azure(provider):
        url = f"{base}/openai/deployments/{quote(provider.azure_deployment or provider.model)}/chat/completions?api-version={quote(provider.azure_api_version or DEFAULT_AZURE_API_VERSION)}"
        headers = {"Content-Type": "application/json", "api-key": provider.api_key}
    else:
        url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {provider.api_key}"}
    headers.update(provider.headers)
    return url, headers


def _extract_text(data: dict[str, Any]) -> tuple[str, Any, str | None]:
    choices = data.get("choices") or []
    message = choices[0].get("message") if choices and isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        return "", None, None
    content, reasoning = message.get("content"), message.get("reasoning_content")
    if isinstance(content, str):
        return content, content, str(reasoning) if reasoning is not None else None
    if isinstance(content, list):
        text = "\n".join(str(item.get("text") or item.get("content")) for item in content if isinstance(item, dict) and (item.get("text") or item.get("content")))
        return text, content, str(reasoning) if reasoning is not None else None
    return "", content, str(reasoning) if reasoning is not None else None


def call_llm_once(request: LLMRequest, *, provider: str | ProviderConfig = "auto", env_file: str | Path | None = None, provider_pool_json: str | Path | None = None, timeout_sec: float | None = None, opener: Any = None, observer: Observer | None = None) -> LLMResponse:
    selected = provider if isinstance(provider, ProviderConfig) else resolve_provider(provider=provider, model=request.model, env_file=env_file, provider_pool_json=provider_pool_json)
    timeout = float(timeout_sec or selected.timeout_sec)
    body = request.to_body()
    if _is_azure(selected):
        body.pop("model", None)
    url, headers = _url_headers(selected)
    started_at, started = datetime.now(timezone.utc).isoformat(), time.monotonic()
    if observer:
        observer("llm.request", {"provider": selected.name, "model": selected.model, "url": url, "body": body, "metadata": request.metadata})
    try:
        http_request = Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
        context = None if selected.verify_ssl else ssl._create_unverified_context()  # noqa: SLF001
        with (opener or urlopen)(http_request, timeout=timeout, context=context) as response:
            status = int(getattr(response, "status", 200))
            data = json.loads(response.read().decode("utf-8", errors="replace"))
        text, content, reasoning = _extract_text(data)
        result = LLMResponse(200 <= status < 300 and bool(text.strip()), selected.name, selected.model, text, content, reasoning, data.get("usage") if isinstance(data.get("usage"), dict) else None, data, status_code=status, started_at=started_at, elapsed_sec=round(time.monotonic() - started, 3))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace") if hasattr(exc, "read") else str(exc)
        result = LLMResponse(False, selected.name, selected.model, error=f"HTTPError {exc.code}: {detail[-2000:]}", status_code=exc.code, started_at=started_at, elapsed_sec=round(time.monotonic() - started, 3))
    except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        result = LLMResponse(False, selected.name, selected.model, error=f"{type(exc).__name__}: {exc}", started_at=started_at, elapsed_sec=round(time.monotonic() - started, 3))
    if observer:
        observer("llm.response", result.to_dict())
    return result


def call_llm(request: LLMRequest, *, provider: str | ProviderConfig = "auto", retries: int = 2, backoff_sec: float = 1.0, observer: Observer | None = None, **kwargs: Any) -> LLMResponse:
    """Call with bounded exponential retry for transient failures."""

    last: LLMResponse | None = None
    for attempt in range(1, retries + 2):
        last = call_llm_once(request, provider=provider, observer=observer, **kwargs)
        last = LLMResponse(**{**last.to_dict(), "attempts": attempt})
        if last.ok or (last.status_code is not None and last.status_code < 500 and last.status_code != 429):
            return last
        if attempt <= retries:
            time.sleep(backoff_sec * 2 ** (attempt - 1))
    assert last is not None
    return last
