"""GitHub operations implemented through the GitHub CLI."""

from __future__ import annotations

from collections.abc import Callable
import json
import shutil
import time
from typing import Any
from urllib.parse import urlencode

from .config import DiscoveryProfile
from .exceptions import ConfigurationError, ExternalCommandError, IdentityMismatchError
from .executor import CommandRunner
from .models import DoctorCheck, GitHubIdentity, IssueCandidate, PullRequestInfo, RepositoryCandidate


class GitHubAdapter:
    def __init__(
        self,
        runner: CommandRunner,
        *,
        hostname: str = "github.com",
        search_delay_seconds: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.runner = runner
        self.hostname = hostname
        self.search_delay_seconds = search_delay_seconds
        self.sleep = sleep
        self._last_search_at: float | None = None

    def cli_available(self) -> bool:
        return shutil.which("gh") is not None

    def git_available(self) -> bool:
        return shutil.which("git") is not None

    def doctor_checks(self) -> list[DoctorCheck]:
        git_available = self.git_available()
        gh_available = self.cli_available()
        checks = [
            DoctorCheck(
                name="git",
                ok=git_available,
                detail="Git is available on PATH." if git_available else "Git was not found on PATH.",
            ),
            DoctorCheck(
                name="gh",
                ok=gh_available,
                detail="GitHub CLI is available on PATH."
                if gh_available
                else "GitHub CLI (`gh`) was not found on PATH.",
            ),
        ]

        if gh_available:
            try:
                self.runner.run_checked(
                    ["gh", "auth", "status", "--hostname", self.hostname],
                    timeout=20,
                )
                checks.append(
                    DoctorCheck(
                        name="gh-auth",
                        ok=True,
                        detail=f"`gh` is authenticated against {self.hostname}.",
                    )
                )
            except ExternalCommandError as error:
                checks.append(
                    DoctorCheck(
                        name="gh-auth",
                        ok=False,
                        detail=self._format_auth_error(error),
                    )
                )

        for config_name in ("user.name", "user.email"):
            result = self.runner.run(["git", "config", "--get", config_name], timeout=10)
            checks.append(
                DoctorCheck(
                    name=f"git-{config_name}",
                    ok=result.exit_code == 0 and bool(result.stdout.strip()),
                    detail=result.stdout.strip()
                    if result.exit_code == 0 and result.stdout.strip()
                    else f"Git config `{config_name}` is not set.",
                )
            )

        return checks

    @staticmethod
    def _format_auth_error(error: ExternalCommandError) -> str:
        detail = error.stderr.strip() or error.stdout.strip() or "GitHub CLI is not authenticated."
        normalized = detail.lower()
        if "failed to read configuration" in normalized and "access is denied" in normalized:
            return (
                "GitHub CLI is installed but could not read its config. "
                "In restricted environments, rerun outside the sandbox or set GH_TOKEN."
            )
        return detail

    def _gh_json(self, args: list[str]) -> Any:
        result = self.runner.run_checked(["gh", *args], timeout=60)
        return json.loads(result.stdout)

    def _gh_get_json(self, endpoint: str, params: dict[str, Any] | None = None) -> Any:
        if endpoint.startswith("search/"):
            self._throttle_search_api()
        if params:
            query = urlencode(
                {key: value for key, value in params.items() if value is not None},
                doseq=True,
            )
            endpoint = f"{endpoint}?{query}"
        return self._gh_json(["api", endpoint])

    def _throttle_search_api(self) -> None:
        if self.search_delay_seconds <= 0:
            return

        now = time.monotonic()
        if self._last_search_at is not None:
            elapsed = now - self._last_search_at
            remaining = self.search_delay_seconds - elapsed
            if remaining > 0:
                self.sleep(remaining)
                now = time.monotonic()
        self._last_search_at = now

    def _repository_queries(self, profile: DiscoveryProfile) -> list[str]:
        strict_qualifiers = [f"topic:{topic}" for topic in profile.topics]
        strict_qualifiers.extend(f"language:{language}" for language in profile.languages)
        strict_qualifiers.extend(["is:public", "fork:false", "archived:false"])

        base_qualifiers = [f"language:{language}" for language in profile.languages]
        base_qualifiers.extend(["is:public", "fork:false", "archived:false"])

        qualifier_sets = []
        if profile.topics:
            primary_topic_qualifiers = [f"topic:{profile.topics[0]}", *base_qualifiers]
            qualifier_sets.append(primary_topic_qualifiers)
        qualifier_sets.append(strict_qualifiers)
        qualifier_sets.append(base_qualifiers)
        contribution_qualifiers = ["good-first-issues:>0", "help-wanted-issues:>0"]

        scopes: list[list[str]] = []
        if profile.keywords:
            quoted_keywords = [f'"{keyword}"' for keyword in profile.keywords if keyword.strip()]
            if quoted_keywords:
                for qualifiers in qualifier_sets:
                    scopes.append([*quoted_keywords, *qualifiers])
                    scopes.extend([keyword, *qualifiers] for keyword in quoted_keywords)
        scopes.extend(qualifier_sets)

        queries: list[str] = []
        for scope in scopes:
            queries.extend(" ".join([*scope, qualifier]) for qualifier in contribution_qualifiers)
            queries.append(" ".join(scope))

        # Preserve order while dropping duplicate query strings.
        seen: set[str] = set()
        unique_queries: list[str] = []
        for query in queries:
            normalized = query.strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            unique_queries.append(normalized)
        return unique_queries

    def resolve_identity(self) -> GitHubIdentity:
        if not self.cli_available():
            raise ConfigurationError("GitHub CLI (`gh`) is required for GitHub operations.")

        self.runner.run_checked(
            ["gh", "auth", "status", "--hostname", self.hostname],
            timeout=20,
        )
        user_data = self._gh_json(["api", "user"])
        return GitHubIdentity(
            login=user_data["login"],
            hostname=self.hostname,
            auth_source="gh",
        )

    def assert_identity(self, expected_login: str) -> GitHubIdentity:
        current = self.resolve_identity()
        if current.login != expected_login:
            raise IdentityMismatchError(
                f"Active GitHub login changed from `{expected_login}` to `{current.login}`."
            )
        return current

    def search_repositories(self, profile: DiscoveryProfile) -> list[RepositoryCandidate]:
        repositories: list[RepositoryCandidate] = []
        seen_full_names: set[str] = set()

        for query in self._repository_queries(profile):
            payload = self._gh_get_json(
                "search/repositories",
                {
                    "q": query,
                    "per_page": profile.repo_limit,
                    "sort": "updated",
                    "order": "desc",
                },
            )
            for item in payload.get("items") or []:
                repository = RepositoryCandidate.from_repo_api(item)
                if repository.open_issues_count <= 0:
                    continue
                if repository.full_name in seen_full_names:
                    continue
                seen_full_names.add(repository.full_name)
                repositories.append(repository)
                if len(repositories) >= profile.runtime.max_repository_candidates:
                    return repositories

            if repositories:
                return repositories

        return repositories

    def get_repository(self, full_name: str) -> RepositoryCandidate:
        repo_data = self._gh_json(["api", f"repos/{full_name}"])
        community = self.get_repository_community_profile(full_name)
        repository = RepositoryCandidate.from_repo_api(repo_data, community=community)
        if repository.private:
            raise ConfigurationError(f"Repository `{full_name}` is private and out of scope.")
        return repository

    def get_repository_community_profile(self, full_name: str) -> dict[str, Any]:
        result = self.runner.run(
            ["gh", "api", f"repos/{full_name}/community/profile"],
            timeout=30,
        )
        if result.exit_code != 0 or not result.stdout.strip():
            return {}
        return json.loads(result.stdout)

    def search_issues(self, full_name: str, limit: int) -> list[IssueCandidate]:
        query = " ".join(
            [
                f"repo:{full_name}",
                "is:issue",
                "is:open",
                "no:assignee",
                "-label:invalid",
                "-label:wontfix",
            ]
        )
        payload = self._gh_get_json(
            "search/issues",
            {
                "q": query,
                "per_page": limit,
                "sort": "updated",
                "order": "desc",
            },
        )
        issues = []
        for item in payload.get("items") or []:
            if "pull_request" in item:
                continue
            issues.append(IssueCandidate.from_issue_api(item))
        return issues

    def fork_repository(self, full_name: str, *, expected_owner: str) -> dict[str, str]:
        self.runner.run_checked(
            [
                "gh",
                "repo",
                "fork",
                full_name,
                "--clone=false",
                "--remote=false",
                "--default-branch-only",
            ],
            timeout=120,
        )
        repo_name = full_name.split("/", 1)[1]
        fork_data = self._gh_json(["api", f"repos/{expected_owner}/{repo_name}"])
        fork_owner = fork_data["owner"]["login"]
        if fork_owner != expected_owner:
            raise IdentityMismatchError(
                f"Fork owner `{fork_owner}` does not match expected GitHub login `{expected_owner}`."
            )
        return {
            "full_name": fork_data["full_name"],
            "clone_url": fork_data.get("clone_url")
            or f"https://github.com/{fork_data['full_name']}.git",
            "html_url": fork_data.get("html_url") or f"https://github.com/{fork_data['full_name']}",
        }

    def create_pull_request(
        self,
        *,
        repo_full_name: str,
        base_branch: str,
        head_owner: str,
        head_branch: str,
        title: str,
        body: str,
        draft: bool = False,
    ) -> PullRequestInfo:
        args = [
            "gh",
            "api",
            f"repos/{repo_full_name}/pulls",
            "--method",
            "POST",
            "-f",
            f"title={title}",
            "-f",
            f"head={head_owner}:{head_branch}",
            "-f",
            f"base={base_branch}",
            "-f",
            f"body={body}",
        ]
        if draft:
            args.extend(["-F", "draft=true"])
        result = self.runner.run_checked(args, timeout=60)
        payload = json.loads(result.stdout)
        head = payload.get("head") or {}
        repo = head.get("repo") or {}
        owner = (repo.get("owner") or {}).get("login") or head_owner
        if owner != head_owner:
            raise IdentityMismatchError(
                f"Pull request head repo owner `{owner}` does not match `{head_owner}`."
            )
        return PullRequestInfo(
            number=int(payload["number"]),
            url=payload["html_url"],
            head_branch=head.get("ref") or head_branch,
            head_repo=repo.get("full_name") or f"{head_owner}/{repo_full_name.split('/', 1)[1]}",
            head_sha=head.get("sha"),
            state=payload.get("state") or "open",
        )

    def get_pull_request(self, repo_full_name: str, number: int) -> dict[str, Any]:
        return self._gh_json(["api", f"repos/{repo_full_name}/pulls/{number}"])

    def get_check_runs(self, repo_full_name: str, head_sha: str) -> list[dict[str, Any]]:
        payload = self._gh_json(
            ["api", f"repos/{repo_full_name}/commits/{head_sha}/check-runs"]
        )
        return list(payload.get("check_runs") or [])

    def list_review_comments(self, repo_full_name: str, number: int) -> list[dict[str, Any]]:
        return list(
            self._gh_json(["api", f"repos/{repo_full_name}/pulls/{number}/comments"])
        )

    def list_issue_comments(self, repo_full_name: str, number: int) -> list[dict[str, Any]]:
        return list(
            self._gh_json(["api", f"repos/{repo_full_name}/issues/{number}/comments"])
        )
