from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

from agentic_codebase_contributor.discovery import DiscoveryService
from agentic_codebase_contributor.executor import CommandRunner
from agentic_codebase_contributor.models import GeneratedPatch, PendingCheckpoint, RunPhase
from agentic_codebase_contributor.state import ApplicationPaths, StateStore
from agentic_codebase_contributor.workflow import FullAutoWorkflow, HitlWorkflow
from agentic_codebase_contributor.workspace import WorkspaceManager
from tests.helpers import FakeGitHubAdapter, StubProvider, create_local_repo, make_profile, make_scored_target


class WorkflowTests(unittest.TestCase):
    def _runner(self) -> CommandRunner:
        base_env = dict(os.environ)
        base_env.update(
            {
                "GIT_AUTHOR_NAME": "Test User",
                "GIT_AUTHOR_EMAIL": "test@example.com",
                "GIT_COMMITTER_NAME": "Test User",
                "GIT_COMMITTER_EMAIL": "test@example.com",
            }
        )
        return CommandRunner(
            base_env=base_env
        )

    def _build_hitl_workflow(self, temp_dir: Path, github, provider):
        paths = ApplicationPaths.from_root(temp_dir)
        store = StateStore(paths)
        runner = self._runner()
        workspaces = WorkspaceManager(paths, runner)
        workflow = HitlWorkflow(
            profile=make_profile(),
            store=store,
            github=github,
            discovery=DiscoveryService(github),
            provider=provider,
            workspaces=workspaces,
            runner=runner,
        )
        return workflow, store

    def test_hitl_pauses_at_repo_plan_and_pr_checkpoints(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            upstream, bare_fork = create_local_repo(temp_path)
            target = make_scored_target(clone_url=str(upstream))
            github = FakeGitHubAdapter(target=target, fork_clone_url=str(bare_fork))
            provider = StubProvider()
            workflow, _ = self._build_hitl_workflow(temp_path, github, provider)

            first = workflow.start(profile_path=str(temp_path / "profile.toml"))
            self.assertEqual(first.phase, RunPhase.REPO_SELECTION)
            self.assertEqual(first.pending_checkpoint, PendingCheckpoint.REPO)

            second = workflow.resume(first.run_id, approve=PendingCheckpoint.REPO)
            self.assertEqual(second.phase, RunPhase.PLAN_APPROVAL)
            self.assertEqual(second.pending_checkpoint, PendingCheckpoint.PLAN)

            third = workflow.resume(first.run_id, approve=PendingCheckpoint.PLAN)
            self.assertEqual(third.phase, RunPhase.PR_APPROVAL)
            self.assertEqual(third.pending_checkpoint, PendingCheckpoint.PR)

            fourth = workflow.resume(first.run_id, approve=PendingCheckpoint.PR)
            self.assertEqual(fourth.phase, RunPhase.FOLLOW_UP)
            self.assertIsNotNone(fourth.pull_request)
            self.assertEqual(fourth.fork_repository_full_name, "alice/demo-repo")

    def test_full_auto_advances_without_approval_pauses(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            upstream, bare_fork = create_local_repo(temp_path)
            target = make_scored_target(clone_url=str(upstream))
            github = FakeGitHubAdapter(
                target=target,
                fork_clone_url=str(bare_fork),
                check_runs=[{"conclusion": "success"}],
            )
            provider = StubProvider()
            paths = ApplicationPaths.from_root(temp_path)
            store = StateStore(paths)
            runner = self._runner()
            workflow = FullAutoWorkflow(
                profile=make_profile(safe_command_prefixes=["git status --short"]),
                store=store,
                github=github,
                discovery=DiscoveryService(github),
                provider=provider,
                workspaces=WorkspaceManager(paths, runner),
                runner=runner,
            )

            state = workflow.start(profile_path=str(temp_path / "profile.toml"))

            self.assertIn(state.phase, {RunPhase.FOLLOW_UP, RunPhase.COMPLETED})
            self.assertIsNotNone(state.generated_patch)
            self.assertIsNotNone(state.pull_request)
            self.assertIsNone(state.pending_checkpoint)

    def test_resume_after_process_restart_uses_saved_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            upstream, bare_fork = create_local_repo(temp_path)
            target = make_scored_target(clone_url=str(upstream))
            github = FakeGitHubAdapter(target=target, fork_clone_url=str(bare_fork))
            provider = StubProvider()
            workflow, store = self._build_hitl_workflow(temp_path, github, provider)

            state = workflow.start(profile_path=str(temp_path / "profile.toml"))
            self.assertEqual(state.phase, RunPhase.REPO_SELECTION)

            replacement = HitlWorkflow(
                profile=make_profile(),
                store=store,
                github=github,
                discovery=DiscoveryService(github),
                provider=provider,
                workspaces=WorkspaceManager(ApplicationPaths.from_root(temp_path), self._runner()),
                runner=self._runner(),
            )
            resumed = replacement.resume(state.run_id, approve=PendingCheckpoint.REPO)

            self.assertEqual(resumed.phase, RunPhase.PLAN_APPROVAL)
            self.assertEqual(resumed.pending_checkpoint, PendingCheckpoint.PLAN)

    def test_resume_with_identity_mismatch_marks_run_failed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            upstream, bare_fork = create_local_repo(temp_path)
            target = make_scored_target(clone_url=str(upstream))
            github = FakeGitHubAdapter(target=target, fork_clone_url=str(bare_fork))
            provider = StubProvider()
            workflow, store = self._build_hitl_workflow(temp_path, github, provider)

            state = workflow.start(profile_path=str(temp_path / "profile.toml"))

            changed_identity = FakeGitHubAdapter(
                target=target,
                viewer_login="bob",
                fork_clone_url=str(bare_fork),
            )
            replacement = HitlWorkflow(
                profile=make_profile(),
                store=store,
                github=changed_identity,
                discovery=DiscoveryService(changed_identity),
                provider=provider,
                workspaces=WorkspaceManager(ApplicationPaths.from_root(temp_path), self._runner()),
                runner=self._runner(),
            )

            resumed = replacement.resume(state.run_id, approve=PendingCheckpoint.REPO)

            self.assertEqual(resumed.phase, RunPhase.FAILED)
            self.assertIn("Active GitHub login changed", resumed.last_error or "")

    def test_validation_failure_records_stop_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            upstream, bare_fork = create_local_repo(temp_path)
            target = make_scored_target(clone_url=str(upstream))
            failing_patch = GeneratedPatch(
                summary="Update README",
                commit_message="Update README",
                patch=(
                    "diff --git a/README.md b/README.md\n"
                    "--- a/README.md\n"
                    "+++ b/README.md\n"
                    "@@ -1 +1,2 @@\n"
                    " Hello\n"
                    "+Broken validation note.\n"
                ),
                touched_files=["README.md"],
                validation_commands=["git status --badflag"],
            )
            github = FakeGitHubAdapter(target=target, fork_clone_url=str(bare_fork))
            provider = StubProvider(patch=failing_patch)
            workflow, _ = self._build_hitl_workflow(temp_path, github, provider)

            state = workflow.start(profile_path=str(temp_path / "profile.toml"))
            state = workflow.resume(state.run_id, approve=PendingCheckpoint.REPO)
            failed = workflow.resume(state.run_id, approve=PendingCheckpoint.PLAN)

            self.assertEqual(failed.phase, RunPhase.FAILED)
            self.assertTrue(failed.validation_results)
            self.assertEqual(failed.validation_results[0].command, "git status --badflag")
            self.assertIn("Validation failed", failed.last_error or "")

    def test_patch_apply_failure_preserves_generated_patch_and_stderr(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            upstream, bare_fork = create_local_repo(temp_path)
            target = make_scored_target(clone_url=str(upstream))
            invalid_patch = GeneratedPatch(
                summary="Invalid README update",
                commit_message="Invalid README update",
                patch=(
                    "diff --git a/README.md b/README.md\n"
                    "--- a/README.md\n"
                    "+++ b/README.md\n"
                    "@@ -99 +99,2 @@\n"
                    "-missing context\n"
                    "+new context\n"
                ),
                touched_files=["README.md"],
                validation_commands=["git status --short"],
            )
            github = FakeGitHubAdapter(target=target, fork_clone_url=str(bare_fork))
            provider = StubProvider(patch=invalid_patch)
            workflow, store = self._build_hitl_workflow(temp_path, github, provider)

            state = workflow.start(profile_path=str(temp_path / "profile.toml"))
            state = workflow.resume(state.run_id, approve=PendingCheckpoint.REPO)
            failed = workflow.resume(state.run_id, approve=PendingCheckpoint.PLAN)

            self.assertEqual(failed.phase, RunPhase.FAILED)
            self.assertIsNotNone(failed.generated_patch)
            self.assertEqual(failed.generated_patch.patch, invalid_patch.patch)
            self.assertIn("git apply", failed.last_error or "")
            self.assertIn("error:", failed.last_error or "")

            reloaded = store.load(failed.run_id)
            self.assertIsNotNone(reloaded.generated_patch)
            self.assertEqual(reloaded.generated_patch.patch, invalid_patch.patch)


if __name__ == "__main__":
    unittest.main()
