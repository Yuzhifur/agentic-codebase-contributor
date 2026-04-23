from __future__ import annotations

import unittest

from agentic_codebase_contributor.discovery import DiscoveryService
from tests.helpers import make_issue, make_profile, make_repository


class IssueSearchCountingGitHub:
    def __init__(self) -> None:
        empty_repository = make_repository(clone_url="https://example.com/empty.git")
        empty_repository.name = "empty-repo"
        empty_repository.full_name = "octocat/empty-repo"
        empty_repository.open_issues_count = 0

        active_repository = make_repository(clone_url="https://example.com/active.git")
        active_repository.name = "active-repo"
        active_repository.full_name = "octocat/active-repo"
        active_repository.open_issues_count = 3

        self.repositories = [empty_repository, active_repository]
        self.issue_searches: list[str] = []

    def search_repositories(self, profile):
        return self.repositories

    def get_repository(self, full_name: str):
        return next(
            repository
            for repository in self.repositories
            if repository.full_name == full_name
        )

    def search_issues(self, full_name: str, limit: int):
        self.issue_searches.append(full_name)
        return [make_issue()]


class DiscoveryTests(unittest.TestCase):
    def test_scoring_prefers_active_repositories_and_bounded_issues(self) -> None:
        service = DiscoveryService(github=None)  # type: ignore[arg-type]
        repository = make_repository(clone_url="https://example.com/repo.git")
        issue = make_issue()

        repository_score, repo_reasons = service.score_repository(
            repository,
            risk_strategy="balanced",
        )
        issue_score, issue_reasons = service.score_issue(
            issue,
            risk_strategy="prefer-small",
        )

        self.assertGreater(repository_score, 0.5)
        self.assertGreater(issue_score, 0.5)
        self.assertTrue(repo_reasons)
        self.assertTrue(issue_reasons)

    def test_discovery_skips_repositories_without_open_issue_count(self) -> None:
        github = IssueSearchCountingGitHub()
        service = DiscoveryService(github)  # type: ignore[arg-type]

        targets = service.discover_targets(make_profile())

        self.assertEqual(github.issue_searches, ["octocat/active-repo"])
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0].repository.full_name, "octocat/active-repo")


if __name__ == "__main__":
    unittest.main()
