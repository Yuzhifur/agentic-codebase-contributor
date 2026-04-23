"""Configuration loading for discovery profiles."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import shlex
import tomllib

from .exceptions import ConfigurationError


@dataclass(slots=True)
class ProviderConfig:
    name: str = "openai"
    model: str = "gpt-5.4"
    reasoning_effort: str = "medium"
    api_base: str = "https://api.openai.com/v1"


@dataclass(slots=True)
class RuntimeLimits:
    command_timeout_seconds: int = 900
    max_patch_attempts: int = 1
    max_repository_candidates: int = 5
    max_issue_candidates: int = 5


@dataclass(slots=True)
class DiscoveryProfile:
    name: str
    keywords: list[str]
    topics: list[str]
    languages: list[str]
    repo_limit: int
    issue_limit: int
    risk_strategy: str
    minimum_score: float
    provider: ProviderConfig = field(default_factory=ProviderConfig)
    runtime: RuntimeLimits = field(default_factory=RuntimeLimits)
    safe_command_prefixes: list[str] = field(default_factory=list)

    @property
    def allowed_command_prefixes(self) -> list[list[str]]:
        return [shlex.split(prefix, posix=False) for prefix in self.safe_command_prefixes]


def load_profile(path: str | Path) -> DiscoveryProfile:
    profile_path = Path(path)
    if not profile_path.exists():
        raise ConfigurationError(f"Profile file not found: {profile_path}")

    with profile_path.open("rb") as handle:
        raw = tomllib.load(handle)

    discovery = raw.get("discovery") or {}
    provider = raw.get("provider") or {}
    runtime = raw.get("runtime") or {}
    validation = raw.get("validation") or {}

    keywords = list(discovery.get("keywords") or [])
    topics = list(discovery.get("topics") or [])
    languages = list(discovery.get("languages") or [])
    if not keywords and not topics:
        raise ConfigurationError(
            "Profile must define at least one discovery keyword or topic."
        )

    return DiscoveryProfile(
        name=raw.get("name") or profile_path.stem,
        keywords=keywords,
        topics=topics,
        languages=languages,
        repo_limit=int(discovery.get("repo_limit") or 5),
        issue_limit=int(discovery.get("issue_limit") or 5),
        risk_strategy=str(discovery.get("risk_strategy") or "balanced"),
        minimum_score=float(discovery.get("minimum_score") or 0.45),
        provider=ProviderConfig(
            name=str(provider.get("name") or "openai"),
            model=str(provider.get("model") or "gpt-5.4"),
            reasoning_effort=str(provider.get("reasoning_effort") or "medium"),
            api_base=str(provider.get("api_base") or "https://api.openai.com/v1"),
        ),
        runtime=RuntimeLimits(
            command_timeout_seconds=int(runtime.get("command_timeout_seconds") or 900),
            max_patch_attempts=int(runtime.get("max_patch_attempts") or 1),
            max_repository_candidates=int(
                runtime.get("max_repository_candidates")
                or discovery.get("repo_limit")
                or 5
            ),
            max_issue_candidates=int(
                runtime.get("max_issue_candidates")
                or discovery.get("issue_limit")
                or 5
            ),
        ),
        safe_command_prefixes=list(validation.get("safe_command_prefixes") or []),
    )
