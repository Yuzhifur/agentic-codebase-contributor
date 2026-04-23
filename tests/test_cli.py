from __future__ import annotations

import io
from unittest import mock
import unittest

from agentic_codebase_contributor.cli import main
from agentic_codebase_contributor.models import DoctorCheck, RunMode, RunPhase, RunState


def make_state(phase: RunPhase = RunPhase.REPO_SELECTION) -> RunState:
    return RunState(
        run_id="run-123",
        mode=RunMode.HITL,
        phase=phase,
        profile_path="/tmp/profile.toml",
        viewer_login="alice",
        created_at="2026-04-13T00:00:00+00:00",
        updated_at="2026-04-13T00:00:00+00:00",
    )


class CliTests(unittest.TestCase):
    def test_doctor_command_returns_nonzero_when_any_check_fails(self) -> None:
        fake_app = mock.Mock()
        fake_app.doctor.return_value = [
            DoctorCheck(name="python", ok=True, detail="ok"),
            DoctorCheck(name="gh", ok=False, detail="missing"),
        ]
        stdout = io.StringIO()
        with mock.patch("agentic_codebase_contributor.cli.ContributorApplication", return_value=fake_app):
            with mock.patch("sys.stdout", stdout):
                exit_code = main(["doctor", "--profile", "profiles/example.toml"])

        self.assertEqual(exit_code, 1)
        self.assertIn("[FAIL] gh: missing", stdout.getvalue())

    def test_run_command_prints_state_json(self) -> None:
        fake_app = mock.Mock()
        fake_app.run.return_value = make_state()
        stdout = io.StringIO()
        with mock.patch("agentic_codebase_contributor.cli.ContributorApplication", return_value=fake_app):
            with mock.patch("sys.stdout", stdout):
                exit_code = main(["run", "--profile", "profiles/example.toml", "--mode", "hitl"])

        self.assertEqual(exit_code, 0)
        self.assertIn('"run_id": "run-123"', stdout.getvalue())
        fake_app.run.assert_called_once()

    def test_resume_command_uses_checkpoint_value(self) -> None:
        fake_app = mock.Mock()
        fake_app.resume.return_value = make_state(RunPhase.PR_APPROVAL)
        stdout = io.StringIO()
        with mock.patch("agentic_codebase_contributor.cli.ContributorApplication", return_value=fake_app):
            with mock.patch("sys.stdout", stdout):
                exit_code = main(["resume", "--run-id", "run-123", "--approve", "plan"])

        self.assertEqual(exit_code, 0)
        self.assertIn('"phase": "pr-approval"', stdout.getvalue())

    def test_status_command_prints_state(self) -> None:
        fake_app = mock.Mock()
        fake_app.status.return_value = make_state(RunPhase.FOLLOW_UP)
        stdout = io.StringIO()
        with mock.patch("agentic_codebase_contributor.cli.ContributorApplication", return_value=fake_app):
            with mock.patch("sys.stdout", stdout):
                exit_code = main(["status", "--run-id", "run-123"])

        self.assertEqual(exit_code, 0)
        self.assertIn('"phase": "follow-up"', stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
