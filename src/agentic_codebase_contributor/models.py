"""Core domain models and serialization helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


def _coerce_string_list(raw_items: Any) -> list[str]:
    values: list[str] = []
    if not isinstance(raw_items, list):
        return values
    for raw_item in raw_items:
        if isinstance(raw_item, str):
            value = raw_item.strip()
        elif isinstance(raw_item, dict):
            value = str(
                raw_item.get("action")
                or raw_item.get("step")
                or raw_item.get("summary")
                or raw_item.get("reason")
                or ""
            ).strip()
        else:
            value = ""
        if value:
            values.append(value)
    return values


def _coerce_path_list(raw_items: Any) -> list[str]:
    paths: list[str] = []
    if not isinstance(raw_items, list):
        return paths
    for raw_item in raw_items:
        if isinstance(raw_item, str):
            value = raw_item.strip()
        elif isinstance(raw_item, dict):
            value = str(raw_item.get("path") or raw_item.get("file") or "").strip()
        else:
            value = ""
        if value:
            paths.append(value)
    return paths


class RunMode(str, Enum):
    HITL = "hitl"
    FULL_AUTO = "full-auto"


class RunPhase(str, Enum):
    DISCOVERY = "discovery"
    REPO_SELECTION = "repo-selection"
    ANALYSIS = "analysis"
    PLAN_APPROVAL = "plan-approval"
    IMPLEMENTATION = "implementation"
    VALIDATION = "validation"
    PR_APPROVAL = "pr-approval"
    PUBLISH = "publish"
    FOLLOW_UP = "follow-up"
    COMPLETED = "completed"
    FAILED = "failed"


class PendingCheckpoint(str, Enum):
    REPO = "repo"
    PLAN = "plan"
    PR = "pr"


@dataclass(slots=True)
class DoctorCheck:
    name: str
    ok: bool
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "ok": self.ok, "detail": self.detail}


@dataclass(slots=True)
class GitHubIdentity:
    login: str
    hostname: str = "github.com"
    auth_source: str = "gh"

    def to_dict(self) -> dict[str, Any]:
        return {
            "login": self.login,
            "hostname": self.hostname,
            "auth_source": self.auth_source,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GitHubIdentity":
        return cls(
            login=data["login"],
            hostname=data.get("hostname", "github.com"),
            auth_source=data.get("auth_source", "gh"),
        )


@dataclass(slots=True)
class RepositoryCandidate:
    owner: str
    name: str
    full_name: str
    description: str
    html_url: str
    clone_url: str
    default_branch: str
    topics: list[str] = field(default_factory=list)
    language: str | None = None
    stargazers_count: int = 0
    open_issues_count: int = 0
    pushed_at: str = ""
    archived: bool = False
    private: bool = False
    community_health_percentage: int | None = None
    has_contributing_guidelines: bool = False
    has_issue_template: bool = False
    has_pull_request_template: bool = False

    @classmethod
    def from_repo_api(
        cls,
        item: dict[str, Any],
        *,
        community: dict[str, Any] | None = None,
    ) -> "RepositoryCandidate":
        community = community or {}
        files = community.get("files") or {}
        owner = item.get("owner", {})
        owner_login = owner["login"] if isinstance(owner, dict) else str(owner)
        return cls(
            owner=owner_login,
            name=item["name"],
            full_name=item["full_name"],
            description=item.get("description") or "",
            html_url=item.get("html_url") or f"https://github.com/{item['full_name']}",
            clone_url=item.get("clone_url") or f"https://github.com/{item['full_name']}.git",
            default_branch=item.get("default_branch") or "main",
            topics=list(item.get("topics") or []),
            language=item.get("language"),
            stargazers_count=int(item.get("stargazers_count") or 0),
            open_issues_count=int(item.get("open_issues_count") or 0),
            pushed_at=item.get("pushed_at") or "",
            archived=bool(item.get("archived") or False),
            private=bool(item.get("private") or False),
            community_health_percentage=community.get("health_percentage"),
            has_contributing_guidelines=bool(files.get("contributing")),
            has_issue_template=bool(files.get("issue_template")),
            has_pull_request_template=bool(files.get("pull_request_template")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "owner": self.owner,
            "name": self.name,
            "full_name": self.full_name,
            "description": self.description,
            "html_url": self.html_url,
            "clone_url": self.clone_url,
            "default_branch": self.default_branch,
            "topics": self.topics,
            "language": self.language,
            "stargazers_count": self.stargazers_count,
            "open_issues_count": self.open_issues_count,
            "pushed_at": self.pushed_at,
            "archived": self.archived,
            "private": self.private,
            "community_health_percentage": self.community_health_percentage,
            "has_contributing_guidelines": self.has_contributing_guidelines,
            "has_issue_template": self.has_issue_template,
            "has_pull_request_template": self.has_pull_request_template,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RepositoryCandidate":
        return cls(**data)


@dataclass(slots=True)
class IssueCandidate:
    number: int
    title: str
    html_url: str
    body_excerpt: str
    state: str
    labels: list[str] = field(default_factory=list)
    comments: int = 0
    updated_at: str = ""

    @classmethod
    def from_issue_api(cls, item: dict[str, Any]) -> "IssueCandidate":
        labels = []
        for label in item.get("labels") or []:
            if isinstance(label, dict):
                labels.append(str(label.get("name") or ""))
            else:
                labels.append(str(label))
        return cls(
            number=int(item["number"]),
            title=item["title"],
            html_url=item["html_url"],
            body_excerpt=(item.get("body") or "")[:1200],
            state=item.get("state") or "open",
            labels=labels,
            comments=int(item.get("comments") or 0),
            updated_at=item.get("updated_at") or "",
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "title": self.title,
            "html_url": self.html_url,
            "body_excerpt": self.body_excerpt,
            "state": self.state,
            "labels": self.labels,
            "comments": self.comments,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "IssueCandidate":
        return cls(**data)


@dataclass(slots=True)
class ScoredTarget:
    repository: RepositoryCandidate
    issue: IssueCandidate
    repository_score: float
    issue_score: float
    combined_score: float
    rationale: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "repository": self.repository.to_dict(),
            "issue": self.issue.to_dict(),
            "repository_score": self.repository_score,
            "issue_score": self.issue_score,
            "combined_score": self.combined_score,
            "rationale": self.rationale,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ScoredTarget":
        return cls(
            repository=RepositoryCandidate.from_dict(data["repository"]),
            issue=IssueCandidate.from_dict(data["issue"]),
            repository_score=float(data["repository_score"]),
            issue_score=float(data["issue_score"]),
            combined_score=float(data["combined_score"]),
            rationale=list(data.get("rationale") or []),
        )


@dataclass(slots=True)
class RepositorySnapshot:
    tree_overview: list[str] = field(default_factory=list)
    readme_excerpt: str = ""
    focused_files: dict[str, str] = field(default_factory=dict)
    diff_excerpt: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "tree_overview": self.tree_overview,
            "readme_excerpt": self.readme_excerpt,
            "focused_files": self.focused_files,
            "diff_excerpt": self.diff_excerpt,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RepositorySnapshot":
        return cls(
            tree_overview=list(data.get("tree_overview") or []),
            readme_excerpt=data.get("readme_excerpt") or "",
            focused_files=dict(data.get("focused_files") or {}),
            diff_excerpt=data.get("diff_excerpt") or "",
        )


@dataclass(slots=True)
class ChangePlan:
    summary: str
    rationale: list[str]
    files_to_inspect: list[str]
    validation_commands: list[str]
    branch_name: str
    proposed_steps: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "rationale": self.rationale,
            "files_to_inspect": self.files_to_inspect,
            "validation_commands": self.validation_commands,
            "branch_name": self.branch_name,
            "proposed_steps": self.proposed_steps,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChangePlan":
        return cls(
            summary=data.get("summary") or "",
            rationale=_coerce_string_list(data.get("rationale")),
            files_to_inspect=_coerce_path_list(data.get("files_to_inspect")),
            validation_commands=_coerce_string_list(data.get("validation_commands")),
            branch_name=data.get("branch_name") or "",
            proposed_steps=_coerce_string_list(data.get("proposed_steps")),
        )


@dataclass(slots=True)
class GeneratedFileUpdate:
    path: str
    content: str

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "content": self.content}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GeneratedFileUpdate":
        return cls(
            path=data.get("path") or "",
            content=data.get("content") or "",
        )


@dataclass(slots=True)
class GeneratedPatch:
    summary: str
    commit_message: str
    patch: str
    touched_files: list[str] = field(default_factory=list)
    validation_commands: list[str] = field(default_factory=list)
    file_updates: list[GeneratedFileUpdate] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "commit_message": self.commit_message,
            "patch": self.patch,
            "touched_files": self.touched_files,
            "validation_commands": self.validation_commands,
            "file_updates": [update.to_dict() for update in self.file_updates],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GeneratedPatch":
        return cls(
            summary=data.get("summary") or "",
            commit_message=data.get("commit_message") or "",
            patch=data.get("patch") or "",
            touched_files=list(data.get("touched_files") or []),
            validation_commands=list(data.get("validation_commands") or []),
            file_updates=[
                GeneratedFileUpdate.from_dict(update)
                for update in data.get("file_updates") or []
            ],
        )


@dataclass(slots=True)
class PullRequestDraft:
    title: str
    body: str
    draft: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"title": self.title, "body": self.body, "draft": self.draft}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PullRequestDraft":
        return cls(
            title=data.get("title") or "",
            body=data.get("body") or "",
            draft=bool(data.get("draft") or False),
        )


@dataclass(slots=True)
class ValidationResult:
    command: str
    allowed: bool
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "command": self.command,
            "allowed": self.allowed,
            "exit_code": self.exit_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "timed_out": self.timed_out,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ValidationResult":
        return cls(
            command=data.get("command") or "",
            allowed=bool(data.get("allowed")),
            exit_code=data.get("exit_code"),
            stdout=data.get("stdout") or "",
            stderr=data.get("stderr") or "",
            timed_out=bool(data.get("timed_out") or False),
        )


@dataclass(slots=True)
class PullRequestInfo:
    number: int
    url: str
    head_branch: str
    head_repo: str
    head_sha: str | None = None
    state: str = "open"

    def to_dict(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "url": self.url,
            "head_branch": self.head_branch,
            "head_repo": self.head_repo,
            "head_sha": self.head_sha,
            "state": self.state,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PullRequestInfo":
        return cls(
            number=int(data["number"]),
            url=data["url"],
            head_branch=data["head_branch"],
            head_repo=data["head_repo"],
            head_sha=data.get("head_sha"),
            state=data.get("state") or "open",
        )


@dataclass(slots=True)
class FollowUpRecommendation:
    status_summary: str
    action: str
    draft_response: str | None = None
    next_steps: list[str] = field(default_factory=list)
    should_apply_patch: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "status_summary": self.status_summary,
            "action": self.action,
            "draft_response": self.draft_response,
            "next_steps": self.next_steps,
            "should_apply_patch": self.should_apply_patch,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FollowUpRecommendation":
        return cls(
            status_summary=data.get("status_summary") or "",
            action=data.get("action") or "none",
            draft_response=data.get("draft_response"),
            next_steps=list(data.get("next_steps") or []),
            should_apply_patch=bool(data.get("should_apply_patch") or False),
        )


@dataclass(slots=True)
class CheckpointRecord:
    approved: bool = False
    approved_at: str | None = None
    note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "approved": self.approved,
            "approved_at": self.approved_at,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CheckpointRecord":
        return cls(
            approved=bool(data.get("approved") or False),
            approved_at=data.get("approved_at"),
            note=data.get("note"),
        )


@dataclass(slots=True)
class RunState:
    run_id: str
    mode: RunMode
    phase: RunPhase
    profile_path: str
    viewer_login: str
    created_at: str
    updated_at: str
    workspace_path: str | None = None
    pending_checkpoint: PendingCheckpoint | None = None
    approvals: dict[str, CheckpointRecord] = field(default_factory=dict)
    target_candidates: list[ScoredTarget] = field(default_factory=list)
    selected_target: ScoredTarget | None = None
    plan: ChangePlan | None = None
    generated_patch: GeneratedPatch | None = None
    pr_draft: PullRequestDraft | None = None
    pull_request: PullRequestInfo | None = None
    validation_results: list[ValidationResult] = field(default_factory=list)
    follow_up: FollowUpRecommendation | None = None
    fork_repository_full_name: str | None = None
    fork_remote_url: str | None = None
    last_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "mode": self.mode.value,
            "phase": self.phase.value,
            "profile_path": self.profile_path,
            "viewer_login": self.viewer_login,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "workspace_path": self.workspace_path,
            "pending_checkpoint": self.pending_checkpoint.value if self.pending_checkpoint else None,
            "approvals": {key: value.to_dict() for key, value in self.approvals.items()},
            "target_candidates": [candidate.to_dict() for candidate in self.target_candidates],
            "selected_target": self.selected_target.to_dict() if self.selected_target else None,
            "plan": self.plan.to_dict() if self.plan else None,
            "generated_patch": self.generated_patch.to_dict() if self.generated_patch else None,
            "pr_draft": self.pr_draft.to_dict() if self.pr_draft else None,
            "pull_request": self.pull_request.to_dict() if self.pull_request else None,
            "validation_results": [result.to_dict() for result in self.validation_results],
            "follow_up": self.follow_up.to_dict() if self.follow_up else None,
            "fork_repository_full_name": self.fork_repository_full_name,
            "fork_remote_url": self.fork_remote_url,
            "last_error": self.last_error,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RunState":
        approvals = {
            key: CheckpointRecord.from_dict(value)
            for key, value in (data.get("approvals") or {}).items()
        }
        return cls(
            run_id=data["run_id"],
            mode=RunMode(data["mode"]),
            phase=RunPhase(data["phase"]),
            profile_path=data["profile_path"],
            viewer_login=data["viewer_login"],
            created_at=data["created_at"],
            updated_at=data["updated_at"],
            workspace_path=data.get("workspace_path"),
            pending_checkpoint=PendingCheckpoint(data["pending_checkpoint"])
            if data.get("pending_checkpoint")
            else None,
            approvals=approvals,
            target_candidates=[
                ScoredTarget.from_dict(candidate)
                for candidate in data.get("target_candidates") or []
            ],
            selected_target=ScoredTarget.from_dict(data["selected_target"])
            if data.get("selected_target")
            else None,
            plan=ChangePlan.from_dict(data["plan"]) if data.get("plan") else None,
            generated_patch=GeneratedPatch.from_dict(data["generated_patch"])
            if data.get("generated_patch")
            else None,
            pr_draft=PullRequestDraft.from_dict(data["pr_draft"])
            if data.get("pr_draft")
            else None,
            pull_request=PullRequestInfo.from_dict(data["pull_request"])
            if data.get("pull_request")
            else None,
            validation_results=[
                ValidationResult.from_dict(result)
                for result in data.get("validation_results") or []
            ],
            follow_up=FollowUpRecommendation.from_dict(data["follow_up"])
            if data.get("follow_up")
            else None,
            fork_repository_full_name=data.get("fork_repository_full_name"),
            fork_remote_url=data.get("fork_remote_url"),
            last_error=data.get("last_error"),
        )

    @property
    def is_terminal(self) -> bool:
        return self.phase in {RunPhase.COMPLETED, RunPhase.FAILED}
