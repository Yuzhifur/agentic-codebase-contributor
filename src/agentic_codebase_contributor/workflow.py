"""Workflow orchestration for human-in-the-loop and full-auto modes."""

from __future__ import annotations

from pathlib import Path

from .approvals import ApprovalPolicy
from .config import DiscoveryProfile
from .discovery import DiscoveryService
from .exceptions import ConfigurationError, ContributorError, ExternalCommandError
from .executor import CommandRunner, command_matches_prefix, parse_command
from .github_adapter import GitHubAdapter
from .models import GeneratedPatch, PendingCheckpoint, RunMode, RunPhase, RunState, ValidationResult
from .provider import AgentProvider
from .state import StateStore
from .workspace import WorkspaceManager


class BaseWorkflow:
    def __init__(
        self,
        *,
        profile: DiscoveryProfile,
        store: StateStore,
        github: GitHubAdapter,
        discovery: DiscoveryService,
        provider: AgentProvider,
        workspaces: WorkspaceManager,
        runner: CommandRunner,
        mode: RunMode,
    ) -> None:
        self.profile = profile
        self.store = store
        self.github = github
        self.discovery = discovery
        self.provider = provider
        self.workspaces = workspaces
        self.runner = runner
        self.mode = mode
        self.approvals = ApprovalPolicy(mode)

    def start(self, *, profile_path: str) -> RunState:
        state = self.store.create_run(
            mode=self.mode,
            profile_path=Path(profile_path),
            viewer_login="(pending-github-auth)",
        )
        try:
            identity = self.github.resolve_identity()
            state.viewer_login = identity.login
            self.store.save(state)
            return self._advance(state)
        except ContributorError as error:
            return self._mark_failed(state, error)

    def resume(
        self,
        run_id: str,
        *,
        approve: PendingCheckpoint | None = None,
    ) -> RunState:
        state = self.store.load(run_id)
        try:
            self.github.assert_identity(state.viewer_login)
            if approve:
                self.approvals.approve(state, approve, note="Approved from CLI resume.")
            return self._advance(state)
        except ContributorError as error:
            return self._mark_failed(state, error)

    def _advance(self, state: RunState) -> RunState:
        try:
            while not state.is_terminal:
                if state.phase is RunPhase.DISCOVERY:
                    state = self._phase_discovery(state)
                elif state.phase is RunPhase.REPO_SELECTION:
                    state = self._phase_repo_selection(state)
                elif state.phase is RunPhase.ANALYSIS:
                    state = self._phase_analysis(state)
                elif state.phase is RunPhase.PLAN_APPROVAL:
                    state = self._phase_plan_approval(state)
                elif state.phase is RunPhase.IMPLEMENTATION:
                    state = self._phase_implementation(state)
                elif state.phase is RunPhase.PR_APPROVAL:
                    state = self._phase_pr_approval(state)
                elif state.phase is RunPhase.PUBLISH:
                    state = self._phase_publish(state)
                elif state.phase is RunPhase.FOLLOW_UP:
                    return self._phase_follow_up(state)
                else:
                    return state
                if state.pending_checkpoint is not None:
                    return state
            return state
        except ContributorError as error:
            return self._mark_failed(state, error)

    def _mark_failed(self, state: RunState, error: ContributorError) -> RunState:
        state.phase = RunPhase.FAILED
        state.pending_checkpoint = None
        state.last_error = self._format_error(error)
        self.store.save(state)
        return state

    @staticmethod
    def _format_error(error: ContributorError) -> str:
        if isinstance(error, ExternalCommandError):
            detail = (error.stderr or error.stdout).strip()
            if detail:
                return f"{error}: {detail}"
        return str(error)

    def _phase_discovery(self, state: RunState) -> RunState:
        state.target_candidates = self.discovery.discover_targets(self.profile)
        if not state.target_candidates:
            raise ConfigurationError("No contribution targets passed the configured filters.")

        if self.approvals.should_pause(state, PendingCheckpoint.REPO):
            state.phase = RunPhase.REPO_SELECTION
            state.pending_checkpoint = PendingCheckpoint.REPO
            self.store.save(state)
            return state

        state.selected_target = state.target_candidates[0]
        state.phase = RunPhase.ANALYSIS
        state.pending_checkpoint = None
        self.store.save(state)
        return state

    def _phase_repo_selection(self, state: RunState) -> RunState:
        if self.approvals.should_pause(state, PendingCheckpoint.REPO):
            self.store.save(state)
            return state
        state.selected_target = state.target_candidates[0]
        state.pending_checkpoint = None
        state.phase = RunPhase.ANALYSIS
        self.store.save(state)
        return state

    def _phase_analysis(self, state: RunState) -> RunState:
        if state.selected_target is None:
            raise ConfigurationError("A repository and issue must be selected before analysis.")

        state.selected_target.repository = self.github.get_repository(
            state.selected_target.repository.full_name
        )
        repo_dir = self.workspaces.prepare(
            state.run_id,
            state.selected_target.repository.clone_url,
        )
        snapshot = self.workspaces.build_snapshot(repo_dir)
        state.plan = self.provider.draft_change_plan(
            target=state.selected_target,
            snapshot=snapshot,
        )
        if self.approvals.should_pause(state, PendingCheckpoint.PLAN):
            state.phase = RunPhase.PLAN_APPROVAL
            state.pending_checkpoint = PendingCheckpoint.PLAN
            self.store.save(state)
            return state

        state.phase = RunPhase.IMPLEMENTATION
        state.pending_checkpoint = None
        self.store.save(state)
        return state

    def _phase_plan_approval(self, state: RunState) -> RunState:
        if self.approvals.should_pause(state, PendingCheckpoint.PLAN):
            self.store.save(state)
            return state
        state.pending_checkpoint = None
        state.phase = RunPhase.IMPLEMENTATION
        self.store.save(state)
        return state

    def _phase_implementation(self, state: RunState) -> RunState:
        if state.selected_target is None or state.plan is None or state.workspace_path is None:
            raise ConfigurationError("Implementation requires a selected target, plan, and workspace.")

        repo_dir = self.store.workspace_dir(state.run_id) / "repo"
        self.workspaces.ensure_branch(repo_dir, state.plan.branch_name)
        focused_snapshot = self.workspaces.build_snapshot(
            repo_dir,
            focused_files=state.plan.files_to_inspect,
        )
        patch = self._generate_and_apply_patch_with_retries(
            state=state,
            repo_dir=repo_dir,
            focused_snapshot=focused_snapshot,
        )
        if not self.workspaces.has_changes(repo_dir):
            raise ConfigurationError("Provider patch applied cleanly but produced no working tree changes.")

        diff_excerpt = self.workspaces.diff(repo_dir)
        state.validation_results = self._run_validation(
            repo_dir,
            commands=patch.validation_commands or state.plan.validation_commands,
        )
        failing_results = [
            result
            for result in state.validation_results
            if not result.allowed or result.timed_out or result.exit_code not in (0, None)
        ]
        if failing_results:
            state.phase = RunPhase.FAILED
            state.last_error = "Validation failed; inspect validation_results for details."
            self.store.save(state)
            return state

        state.pr_draft = self.provider.draft_pull_request(
            target=state.selected_target,
            plan=state.plan,
            patch=patch,
            diff_excerpt=diff_excerpt,
        )
        if self.approvals.should_pause(state, PendingCheckpoint.PR):
            state.phase = RunPhase.PR_APPROVAL
            state.pending_checkpoint = PendingCheckpoint.PR
            self.store.save(state)
            return state

        state.phase = RunPhase.PUBLISH
        state.pending_checkpoint = None
        self.store.save(state)
        return state

    def _generate_and_apply_patch_with_retries(
        self,
        *,
        state: RunState,
        repo_dir: Path,
        focused_snapshot,
    ):
        if state.selected_target is None or state.plan is None:
            raise ConfigurationError("Patch generation requires a selected target and plan.")

        max_attempts = max(self.profile.runtime.max_patch_attempts, 1)
        previous_patch = None
        previous_error: str | None = None

        for attempt in range(1, max_attempts + 1):
            patch = self.provider.generate_patch(
                target=state.selected_target,
                snapshot=focused_snapshot,
                plan=state.plan,
                attempt=attempt,
                previous_patch=previous_patch,
                previous_error=previous_error,
            )
            state.generated_patch = patch
            self.store.save(state)

            try:
                self._apply_generated_patch(
                    repo_dir=repo_dir,
                    patch=patch,
                    focused_snapshot=focused_snapshot,
                )
                self.store.save(state)
                return patch
            except ContributorError as error:
                previous_patch = patch
                previous_error = self._format_error(error)
                if attempt >= max_attempts:
                    raise ConfigurationError(
                        "Provider patch failed to apply after "
                        f"{max_attempts} attempt(s). Last error: {previous_error}"
                    ) from error

        raise ConfigurationError("Provider patch failed to apply.")

    def _apply_generated_patch(
        self,
        *,
        repo_dir: Path,
        patch: GeneratedPatch,
        focused_snapshot,
    ) -> None:
        if patch.file_updates:
            self.workspaces.apply_file_updates(
                repo_dir,
                patch.file_updates,
                allowed_paths=set(focused_snapshot.focused_files),
            )
            diff = self.workspaces.diff(repo_dir)
            if not diff.strip():
                raise ConfigurationError("Generated file updates produced no working tree diff.")
            patch.patch = diff
            if not patch.touched_files:
                patch.touched_files = [update.path for update in patch.file_updates]
            return

        self.workspaces.apply_patch(repo_dir, patch.patch)

    def _phase_pr_approval(self, state: RunState) -> RunState:
        if self.approvals.should_pause(state, PendingCheckpoint.PR):
            self.store.save(state)
            return state
        state.pending_checkpoint = None
        state.phase = RunPhase.PUBLISH
        self.store.save(state)
        return state

    def _phase_publish(self, state: RunState) -> RunState:
        if (
            state.selected_target is None
            or state.generated_patch is None
            or state.pr_draft is None
            or state.plan is None
        ):
            raise ConfigurationError("Publish requires a target, generated patch, and PR draft.")

        repo_dir = self.store.workspace_dir(state.run_id) / "repo"
        self.github.assert_identity(state.viewer_login)
        fork = self.github.fork_repository(
            state.selected_target.repository.full_name,
            expected_owner=state.viewer_login,
        )
        state.fork_repository_full_name = fork["full_name"]
        state.fork_remote_url = fork["clone_url"]

        self.workspaces.ensure_remote(repo_dir, "fork", fork["clone_url"])
        self.workspaces.commit_all(repo_dir, state.generated_patch.commit_message)
        self.workspaces.push(repo_dir, "fork", state.plan.branch_name)
        head_sha = self.workspaces.head_sha(repo_dir)

        pr_info = self.github.create_pull_request(
            repo_full_name=state.selected_target.repository.full_name,
            base_branch=state.selected_target.repository.default_branch,
            head_owner=state.viewer_login,
            head_branch=state.plan.branch_name,
            title=state.pr_draft.title,
            body=state.pr_draft.body,
            draft=state.pr_draft.draft,
        )
        pr_info.head_sha = head_sha
        state.pull_request = pr_info
        state.phase = RunPhase.FOLLOW_UP
        self.store.save(state)
        return state

    def _phase_follow_up(self, state: RunState) -> RunState:
        if state.selected_target is None or state.pull_request is None:
            raise ConfigurationError("Follow-up requires an open pull request.")

        pr_payload = self.github.get_pull_request(
            state.selected_target.repository.full_name,
            state.pull_request.number,
        )
        head_sha = (pr_payload.get("head") or {}).get("sha") or state.pull_request.head_sha
        check_runs = (
            self.github.get_check_runs(state.selected_target.repository.full_name, head_sha)
            if head_sha
            else []
        )
        review_comments = self.github.list_review_comments(
            state.selected_target.repository.full_name,
            state.pull_request.number,
        )
        issue_comments = self.github.list_issue_comments(
            state.selected_target.repository.full_name,
            state.pull_request.number,
        )
        state.follow_up = self.provider.draft_follow_up(
            state=state,
            pull_request_payload=pr_payload,
            check_runs=check_runs,
            review_comments=review_comments,
            issue_comments=issue_comments,
        )

        all_checks_success = bool(check_runs) and all(
            run.get("conclusion") in {"success", "neutral", "skipped"}
            for run in check_runs
        )
        merged = bool(pr_payload.get("merged_at"))
        state.pull_request.state = "merged" if merged else (pr_payload.get("state") or "open")
        state.pull_request.head_sha = head_sha

        if merged or (all_checks_success and not review_comments):
            state.phase = RunPhase.COMPLETED
        else:
            state.phase = RunPhase.FOLLOW_UP

        self.store.save(state)
        return state

    def _run_validation(self, repo_dir: Path, *, commands: list[str]) -> list[ValidationResult]:
        if not commands:
            return [
                ValidationResult(
                    command="(no validation commands proposed)",
                    allowed=True,
                    exit_code=0,
                    stdout="No validation commands were proposed by the provider.",
                )
            ]

        results: list[ValidationResult] = []
        for command in commands:
            parsed_command = parse_command(command)
            allowed = True
            if self.mode is RunMode.FULL_AUTO:
                allowed = any(
                    command_matches_prefix(parsed_command, prefix)
                    for prefix in self.profile.allowed_command_prefixes
                )
            if not allowed:
                results.append(
                    ValidationResult(
                        command=command,
                        allowed=False,
                        exit_code=None,
                        stderr="Command is not in the configured safe command prefix allowlist.",
                    )
                )
                continue

            result = self.runner.run(
                parsed_command,
                cwd=repo_dir,
                timeout=self.profile.runtime.command_timeout_seconds,
                scrub_secrets=True,
            )
            results.append(
                ValidationResult(
                    command=command,
                    allowed=True,
                    exit_code=result.exit_code,
                    stdout=result.stdout,
                    stderr=result.stderr,
                    timed_out=result.timed_out,
                )
            )
            if result.timed_out or result.exit_code not in (0, None):
                break

        return results


class HitlWorkflow(BaseWorkflow):
    def __init__(self, **kwargs) -> None:
        super().__init__(mode=RunMode.HITL, **kwargs)


class FullAutoWorkflow(BaseWorkflow):
    def __init__(self, **kwargs) -> None:
        super().__init__(mode=RunMode.FULL_AUTO, **kwargs)
