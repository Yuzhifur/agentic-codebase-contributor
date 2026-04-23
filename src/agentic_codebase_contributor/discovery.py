"""Repository discovery and target ranking."""

from __future__ import annotations

from datetime import UTC, datetime

from .config import DiscoveryProfile
from .github_adapter import GitHubAdapter
from .models import IssueCandidate, RepositoryCandidate, ScoredTarget


def _parse_date(raw: str) -> datetime | None:
    if not raw:
        return None
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(UTC)


def _clamp(value: float, lower: float = 0.0, upper: float = 1.0) -> float:
    return max(lower, min(upper, value))


class DiscoveryService:
    def __init__(self, github: GitHubAdapter) -> None:
        self.github = github

    def discover_targets(self, profile: DiscoveryProfile) -> list[ScoredTarget]:
        repositories = self.github.search_repositories(profile)
        targets: list[ScoredTarget] = []

        for repository in repositories[: profile.runtime.max_repository_candidates]:
            enriched_repository = self.github.get_repository(repository.full_name)
            if enriched_repository.open_issues_count <= 0:
                continue
            repository_score, repository_reasons = self.score_repository(
                enriched_repository,
                risk_strategy=profile.risk_strategy,
            )
            issues = self.github.search_issues(
                enriched_repository.full_name,
                profile.runtime.max_issue_candidates,
            )
            for issue in issues:
                issue_score, issue_reasons = self.score_issue(
                    issue,
                    risk_strategy=profile.risk_strategy,
                )
                combined = _clamp(repository_score * 0.55 + issue_score * 0.45)
                rationale = repository_reasons[:2] + issue_reasons[:2]
                targets.append(
                    ScoredTarget(
                        repository=enriched_repository,
                        issue=issue,
                        repository_score=round(repository_score, 3),
                        issue_score=round(issue_score, 3),
                        combined_score=round(combined, 3),
                        rationale=rationale,
                    )
                )

        filtered = [
            target for target in targets if target.combined_score >= profile.minimum_score
        ]
        return sorted(filtered, key=lambda item: item.combined_score, reverse=True)

    def score_repository(
        self,
        repository: RepositoryCandidate,
        *,
        risk_strategy: str,
    ) -> tuple[float, list[str]]:
        reasons: list[str] = []

        pushed_at = _parse_date(repository.pushed_at)
        active_score = 0.25
        if pushed_at:
            age_days = max((datetime.now(UTC) - pushed_at).days, 0)
            if age_days <= 30:
                active_score = 0.95
                reasons.append("Recently updated repository.")
            elif age_days <= 90:
                active_score = 0.75
                reasons.append("Still maintained within the last quarter.")
            elif age_days <= 180:
                active_score = 0.55
                reasons.append("Updated within the last six months.")
            else:
                reasons.append("Repository activity is older, increasing risk.")

        community_score = (repository.community_health_percentage or 40) / 100.0
        if repository.community_health_percentage is not None:
            reasons.append(
                f"Community health score is {repository.community_health_percentage}%."
            )

        docs_score = sum(
            [
                repository.has_contributing_guidelines,
                repository.has_issue_template,
                repository.has_pull_request_template,
            ]
        ) / 3.0
        if docs_score:
            reasons.append("Repository exposes contributor-facing documentation or templates.")

        stars_score = _clamp(repository.stargazers_count / 500.0)
        issues_score = _clamp(repository.open_issues_count / 75.0)
        score = _clamp(
            active_score * 0.35
            + community_score * 0.30
            + docs_score * 0.15
            + stars_score * 0.10
            + issues_score * 0.10
        )

        strategy = risk_strategy.lower()
        if strategy == "prefer-small":
            score = _clamp(score + 0.05 * docs_score)
        elif strategy == "prefer-acceptance":
            score = _clamp(score + 0.05 * community_score + 0.05 * docs_score)

        return score, reasons

    def score_issue(
        self,
        issue: IssueCandidate,
        *,
        risk_strategy: str,
    ) -> tuple[float, list[str]]:
        reasons: list[str] = []
        labels = {label.lower() for label in issue.labels}
        score = 0.25

        if {"good first issue", "help wanted"} & labels:
            score += 0.20
            reasons.append("Maintainers explicitly signal outside contributions.")

        if {"bug", "tests", "test", "documentation", "docs"} & labels:
            score += 0.15
            reasons.append("Issue scope looks well-bounded for an MVP contribution.")

        if len(issue.body_excerpt.strip()) >= 150:
            score += 0.15
            reasons.append("Issue has enough detail to anchor a concrete change.")
        elif issue.body_excerpt.strip():
            score += 0.05

        if 0 <= issue.comments <= 10:
            score += 0.10
        elif issue.comments > 20:
            score -= 0.05
            reasons.append("Long issue discussion may indicate higher coordination cost.")

        title_words = {word.strip(".,:;!?()[]{}").lower() for word in issue.title.split()}
        if {"docs", "documentation", "test", "bug", "typing"} & title_words:
            score += 0.10

        strategy = risk_strategy.lower()
        if strategy == "prefer-small":
            if {"documentation", "docs", "tests", "good first issue"} & labels:
                score += 0.10
            if {"feature", "enhancement", "refactor"} & labels:
                score -= 0.08
        elif strategy == "prefer-acceptance":
            if {"documentation", "good first issue", "help wanted"} & labels:
                score += 0.08

        return _clamp(score), reasons
