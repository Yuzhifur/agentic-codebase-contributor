from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse
import unittest

from agentic_codebase_contributor.config import DiscoveryProfile, ProviderConfig, RuntimeLimits
from agentic_codebase_contributor.executor import CommandResult
from agentic_codebase_contributor.github_adapter import GitHubAdapter


class RecordingRunner:
    def __init__(self, stdout: str | list[str]) -> None:
        if isinstance(stdout, list):
            self.stdout_values = list(stdout)
        else:
            self.stdout_values = [stdout]
        self.commands: list[list[str]] = []

    def run_checked(self, command, **kwargs):
        self.commands.append(list(command))
        stdout = self.stdout_values[0]
        if len(self.stdout_values) > 1:
            stdout = self.stdout_values.pop(0)
        return CommandResult(
            command=list(command),
            exit_code=0,
            stdout=stdout,
            stderr="",
        )

    def run(self, command, **kwargs):
        self.commands.append(list(command))
        return CommandResult(
            command=list(command),
            exit_code=0,
            stdout="",
            stderr="",
        )


class GitHubAdapterTests(unittest.TestCase):
    def test_search_repositories_encodes_keyword_query_as_get_endpoint(self) -> None:
        runner = RecordingRunner(
            json.dumps(
                {
                    "items": [
                        {
                            "name": "demo-repo",
                            "full_name": "octocat/demo-repo",
                            "owner": {"login": "octocat"},
                            "open_issues_count": 2,
                        }
                    ]
                }
            )
        )
        adapter = GitHubAdapter(runner, search_delay_seconds=0)
        profile = DiscoveryProfile(
            name="test-profile",
            keywords=["python agents", "developer tools"],
            topics=["python", "automation", "developer-tools"],
            languages=["Python"],
            repo_limit=5,
            issue_limit=5,
            risk_strategy="balanced",
            minimum_score=0.45,
            provider=ProviderConfig(),
            runtime=RuntimeLimits(max_repository_candidates=1),
        )

        repositories = adapter.search_repositories(profile)

        self.assertEqual(len(repositories), 1)
        self.assertEqual(repositories[0].full_name, "octocat/demo-repo")
        self.assertEqual(runner.commands[0][:2], ["gh", "api"])

        endpoint = runner.commands[0][2]
        parsed = urlparse(f"https://api.github.test/{endpoint}")
        params = parse_qs(parsed.query)

        self.assertEqual(parsed.path, "/search/repositories")
        self.assertEqual(
            params["q"][0],
            '"python agents" "developer tools" topic:python language:Python '
            "is:public fork:false archived:false good-first-issues:>0",
        )
        self.assertEqual(params["per_page"][0], "5")
        self.assertEqual(params["sort"][0], "updated")
        self.assertEqual(params["order"][0], "desc")

    def test_repository_queries_include_relaxed_topic_keyword_fallbacks(self) -> None:
        runner = RecordingRunner(json.dumps({"items": []}))
        adapter = GitHubAdapter(runner, search_delay_seconds=0)
        profile = DiscoveryProfile(
            name="test-profile",
            keywords=["python agents", "developer tools"],
            topics=["python", "automation", "developer-tools"],
            languages=["Python"],
            repo_limit=5,
            issue_limit=5,
            risk_strategy="balanced",
            minimum_score=0.45,
            provider=ProviderConfig(),
            runtime=RuntimeLimits(max_repository_candidates=1),
        )

        queries = adapter._repository_queries(profile)

        self.assertIn(
            '"python agents" topic:python topic:automation topic:developer-tools '
            "language:Python is:public fork:false archived:false good-first-issues:>0",
            queries,
        )
        self.assertIn(
            '"python agents" topic:python language:Python is:public fork:false '
            "archived:false good-first-issues:>0",
            queries,
        )
        self.assertIn(
            '"python agents" language:Python is:public fork:false archived:false '
            "good-first-issues:>0",
            queries,
        )

    def test_search_repositories_skips_repositories_without_open_issue_count(self) -> None:
        runner = RecordingRunner(
            [
                json.dumps(
                    {
                        "items": [
                            {
                                "name": "empty-repo",
                                "full_name": "octocat/empty-repo",
                                "owner": {"login": "octocat"},
                                "open_issues_count": 0,
                            }
                        ]
                    }
                ),
                json.dumps(
                    {
                        "items": [
                            {
                                "name": "active-repo",
                                "full_name": "octocat/active-repo",
                                "owner": {"login": "octocat"},
                                "open_issues_count": 2,
                            }
                        ]
                    }
                ),
            ]
        )
        adapter = GitHubAdapter(runner, search_delay_seconds=0)
        profile = DiscoveryProfile(
            name="test-profile",
            keywords=["python agents"],
            topics=["python"],
            languages=["Python"],
            repo_limit=5,
            issue_limit=5,
            risk_strategy="balanced",
            minimum_score=0.45,
            provider=ProviderConfig(),
            runtime=RuntimeLimits(max_repository_candidates=1),
        )

        repositories = adapter.search_repositories(profile)

        self.assertEqual(len(repositories), 1)
        self.assertEqual(repositories[0].full_name, "octocat/active-repo")

    def test_search_issues_encodes_query_as_get_endpoint(self) -> None:
        runner = RecordingRunner(
            json.dumps(
                {
                    "items": [
                        {
                            "number": 12,
                            "title": "Add README note",
                            "html_url": "https://github.com/octocat/demo-repo/issues/12",
                            "body": "Please add a README note.",
                            "state": "open",
                            "labels": [{"name": "documentation"}],
                            "comments": 1,
                            "updated_at": "2026-04-11T00:00:00Z",
                        }
                    ]
                }
            )
        )
        adapter = GitHubAdapter(runner, search_delay_seconds=0)

        issues = adapter.search_issues("octocat/demo-repo", 5)

        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].number, 12)
        self.assertEqual(runner.commands[0][:2], ["gh", "api"])

        endpoint = runner.commands[0][2]
        parsed = urlparse(f"https://api.github.test/{endpoint}")
        params = parse_qs(parsed.query)

        self.assertEqual(parsed.path, "/search/issues")
        self.assertEqual(
            params["q"][0],
            "repo:octocat/demo-repo is:issue is:open no:assignee -label:invalid -label:wontfix",
        )
        self.assertEqual(params["per_page"][0], "5")
        self.assertEqual(params["sort"][0], "updated")
        self.assertEqual(params["order"][0], "desc")


if __name__ == "__main__":
    unittest.main()
