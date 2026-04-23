"""Provider abstraction and factory."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from .config import ProviderConfig
from .models import (
    ChangePlan,
    DoctorCheck,
    FollowUpRecommendation,
    GeneratedPatch,
    PullRequestDraft,
    RepositorySnapshot,
    RunState,
    ScoredTarget,
)


class AgentProvider(ABC):
    def __init__(self, config: ProviderConfig) -> None:
        self.config = config

    @abstractmethod
    def configuration_checks(self) -> list[DoctorCheck]:
        raise NotImplementedError

    @abstractmethod
    def draft_change_plan(
        self,
        *,
        target: ScoredTarget,
        snapshot: RepositorySnapshot,
    ) -> ChangePlan:
        raise NotImplementedError

    @abstractmethod
    def generate_patch(
        self,
        *,
        target: ScoredTarget,
        snapshot: RepositorySnapshot,
        plan: ChangePlan,
        attempt: int = 1,
        previous_patch: GeneratedPatch | None = None,
        previous_error: str | None = None,
    ) -> GeneratedPatch:
        raise NotImplementedError

    @abstractmethod
    def draft_pull_request(
        self,
        *,
        target: ScoredTarget,
        plan: ChangePlan,
        patch: GeneratedPatch,
        diff_excerpt: str,
    ) -> PullRequestDraft:
        raise NotImplementedError

    @abstractmethod
    def draft_follow_up(
        self,
        *,
        state: RunState,
        pull_request_payload: dict[str, Any],
        check_runs: list[dict[str, Any]],
        review_comments: list[dict[str, Any]],
        issue_comments: list[dict[str, Any]],
    ) -> FollowUpRecommendation:
        raise NotImplementedError


class ProviderFactory:
    @staticmethod
    def create(config: ProviderConfig) -> AgentProvider:
        provider_name = config.name.lower()
        if provider_name == "openai":
            from .openai_provider import OpenAIProvider

            return OpenAIProvider(config)
        raise ValueError(f"Unsupported provider: {config.name}")
