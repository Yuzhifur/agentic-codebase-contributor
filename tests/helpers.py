"""Shared test helpers."""

from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Any

from agentic_codebase_contributor.config import DiscoveryProfile, ProviderConfig, RuntimeLimits
from agentic_codebase_contributor.exceptions import IdentityMismatchError
from agentic_codebase_contributor.models import (
    ChangePlan,
    FollowUpRecommendation,
    GeneratedPatch,
    GitHubIdentity,
    IssueCandidate,
    PullRequestDraft,
    PullRequestInfo,
    RepositoryCandidate,
    RepositorySnapshot,
    RunState,
    ScoredTarget,
)
from agentic_codebase_contributor.provider import AgentProvider


def make_profile(
    *,
    risk_strategy: str = "balanced",
    safe_command_prefixes: list[str] | None = None,
) -> DiscoveryProfile:
    return DiscoveryProfile(
        name="test-profile",
        keywords=["python agents"],
        topics=["python"],
        languages=["Python"],
        repo_limit=5,
        issue_limit=5,
        risk_strategy=risk_strategy,
        minimum_score=0.0,
        provider=ProviderConfig(name="openai", model="gpt-5.4"),
        runtime=RuntimeLimits(
            command_timeout_seconds=30,
            max_patch_attempts=1,
            max_repository_candidates=5,
            max_issue_candidates=5,
        ),
        safe_command_prefixes=safe_command_prefixes or ["git status --short"],
    )


def make_repository(*, clone_url: str) -> RepositoryCandidate:
    return RepositoryCandidate(
        owner="octocat",
        name="demo-repo",
        full_name="octocat/demo-repo",
        description="Demo repository",
        html_url="https://github.com/octocat/demo-repo",
        clone_url=clone_url,
        default_branch="main",
        topics=["python"],
        language="Python",
        stargazers_count=100,
        open_issues_count=4,
        pushed_at="2026-04-10T00:00:00Z",
        archived=False,
        private=False,
        community_health_percentage=80,
        has_contributing_guidelines=True,
        has_issue_template=True,
        has_pull_request_template=True,
    )


def make_issue() -> IssueCandidate:
    return IssueCandidate(
        number=12,
        title="Add README note",
        html_url="https://github.com/octocat/demo-repo/issues/12",
        body_excerpt="Please add a README note so contributors can validate the local workflow.",
        state="open",
        labels=["documentation", "good first issue"],
        comments=1,
        updated_at="2026-04-11T00:00:00Z",
    )


def make_scored_target(*, clone_url: str) -> ScoredTarget:
    return ScoredTarget(
        repository=make_repository(clone_url=clone_url),
        issue=make_issue(),
        repository_score=0.8,
        issue_score=0.9,
        combined_score=0.85,
        rationale=["Recently updated repository.", "Issue scope looks well-bounded."],
    )


class StubProvider(AgentProvider):
    def __init__(
        self,
        *,
        plan: ChangePlan | None = None,
        patch: GeneratedPatch | None = None,
        pr_draft: PullRequestDraft | None = None,
        follow_up: FollowUpRecommendation | None = None,
    ) -> None:
        super().__init__(ProviderConfig(name="openai", model="gpt-5.4"))
        self._plan = plan
        self._patch = patch
        self._pr_draft = pr_draft
        self._follow_up = follow_up

    def configuration_checks(self):
        return []

    def draft_change_plan(
        self,
        *,
        target: ScoredTarget,
        snapshot: RepositorySnapshot,
    ) -> ChangePlan:
        return self._plan or ChangePlan(
            summary="Add a README note for contributors.",
            rationale=["The issue is documentation-only and low risk."],
            files_to_inspect=["README.md"],
            validation_commands=["git status --short"],
            branch_name="codex/issue-12-readme-note",
            proposed_steps=["Update README.md with the requested note."],
        )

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
        return self._patch or GeneratedPatch(
            summary="Document the local workflow in README.",
            commit_message="Add contributor README note",
            patch=(
                "diff --git a/README.md b/README.md\n"
                "--- a/README.md\n"
                "+++ b/README.md\n"
                "@@ -1 +1,3 @@\n"
                " Hello\n"
                "+\n"
                "+Contributor note.\n"
            ),
            touched_files=["README.md"],
            validation_commands=["git status --short"],
        )

    def draft_pull_request(
        self,
        *,
        target: ScoredTarget,
        plan: ChangePlan,
        patch: GeneratedPatch,
        diff_excerpt: str,
    ) -> PullRequestDraft:
        return self._pr_draft or PullRequestDraft(
            title="Add contributor README note",
            body="## Summary\n\nAdds the requested contributor note.\n",
            draft=False,
        )

    def draft_follow_up(
        self,
        *,
        state: RunState,
        pull_request_payload: dict[str, Any],
        check_runs: list[dict[str, Any]],
        review_comments: list[dict[str, Any]],
        issue_comments: list[dict[str, Any]],
    ) -> FollowUpRecommendation:
        return self._follow_up or FollowUpRecommendation(
            status_summary="PR is open and waiting for CI.",
            action="none",
            next_steps=["Resume the run after CI completes."],
            should_apply_patch=False,
        )


class FakeGitHubAdapter:
    def __init__(
        self,
        *,
        target: ScoredTarget,
        viewer_login: str = "alice",
        fork_clone_url: str,
        pull_request_state: str = "open",
        check_runs: list[dict[str, Any]] | None = None,
        review_comments: list[dict[str, Any]] | None = None,
        issue_comments: list[dict[str, Any]] | None = None,
    ) -> None:
        self.target = target
        self.identity = GitHubIdentity(login=viewer_login)
        self.fork_clone_url = fork_clone_url
        self.pull_request_state = pull_request_state
        self.check_runs_payload = check_runs or []
        self.review_comments_payload = review_comments or []
        self.issue_comments_payload = issue_comments or []
        self.created_pull_request: PullRequestInfo | None = None

    def resolve_identity(self) -> GitHubIdentity:
        return self.identity

    def assert_identity(self, expected_login: str) -> GitHubIdentity:
        if self.identity.login != expected_login:
            raise IdentityMismatchError(
                f"Active GitHub login changed from `{expected_login}` to `{self.identity.login}`."
            )
        return self.identity

    def doctor_checks(self):
        return []

    def search_repositories(self, profile):
        return [self.target.repository]

    def get_repository(self, full_name: str):
        return self.target.repository

    def search_issues(self, full_name: str, limit: int):
        return [self.target.issue]

    def fork_repository(self, full_name: str, *, expected_owner: str):
        return {
            "full_name": f"{expected_owner}/{self.target.repository.name}",
            "clone_url": self.fork_clone_url,
            "html_url": f"https://github.com/{expected_owner}/{self.target.repository.name}",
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
        self.created_pull_request = PullRequestInfo(
            number=7,
            url="https://github.com/octocat/demo-repo/pull/7",
            head_branch=head_branch,
            head_repo=f"{head_owner}/{self.target.repository.name}",
            head_sha="deadbeef",
            state=self.pull_request_state,
        )
        return self.created_pull_request

    def get_pull_request(self, repo_full_name: str, number: int):
        return {
            "number": number,
            "state": self.pull_request_state,
            "merged_at": None if self.pull_request_state != "merged" else "2026-04-13T00:00:00Z",
            "head": {
                "sha": "deadbeef",
                "ref": self.created_pull_request.head_branch if self.created_pull_request else "main",
                "repo": {
                    "full_name": self.created_pull_request.head_repo
                    if self.created_pull_request
                    else f"{self.identity.login}/{self.target.repository.name}"
                },
            },
        }

    def get_check_runs(self, repo_full_name: str, head_sha: str):
        return self.check_runs_payload

    def list_review_comments(self, repo_full_name: str, number: int):
        return self.review_comments_payload

    def list_issue_comments(self, repo_full_name: str, number: int):
        return self.issue_comments_payload


def create_local_repo(base_dir: Path) -> tuple[Path, Path]:
    upstream = base_dir / "upstream"
    bare_fork = base_dir / "fork.git"
    upstream.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=upstream, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=upstream, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=upstream, check=True)
    (upstream / "README.md").write_text("Hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=upstream, check=True)
    subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=upstream, check=True)
    subprocess.run(["git", "branch", "-M", "main"], cwd=upstream, check=True)
    subprocess.run(["git", "init", "--bare", str(bare_fork)], check=True)
    return upstream, bare_fork
