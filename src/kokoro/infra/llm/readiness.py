"""Read-only checks for local provider configuration."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from .gateway import DEFAULT_MODEL, load_provider_pool


@dataclass(frozen=True, slots=True)
class ReadinessReport:
    ready: bool
    providers: list[dict]
    error: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def check_readiness(*, provider_pool_json: str | Path | None = None, env_file: str | Path | None = None, model: str = DEFAULT_MODEL) -> ReadinessReport:
    try:
        providers = load_provider_pool(provider_pool_json, model=model, env_file=env_file)
        return ReadinessReport(True, [item.redacted_dict() for item in providers])
    except (ValueError, RuntimeError, OSError) as exc:
        return ReadinessReport(False, [], f"{type(exc).__name__}: {exc}")
