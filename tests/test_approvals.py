from __future__ import annotations

import unittest

from agentic_codebase_contributor.approvals import ApprovalPolicy
from agentic_codebase_contributor.models import PendingCheckpoint, RunMode, RunPhase, RunState


class ApprovalPolicyTests(unittest.TestCase):
    def test_hitl_requires_all_three_checkpoints_and_full_auto_requires_none(self) -> None:
        state = RunState(
            run_id="run-1",
            mode=RunMode.HITL,
            phase=RunPhase.DISCOVERY,
            profile_path="/tmp/profile.toml",
            viewer_login="alice",
            created_at="2026-04-13T00:00:00+00:00",
            updated_at="2026-04-13T00:00:00+00:00",
        )

        hitl = ApprovalPolicy(RunMode.HITL)
        full_auto = ApprovalPolicy(RunMode.FULL_AUTO)

        self.assertTrue(hitl.should_pause(state, PendingCheckpoint.REPO))
        self.assertTrue(hitl.should_pause(state, PendingCheckpoint.PLAN))
        self.assertTrue(hitl.should_pause(state, PendingCheckpoint.PR))
        self.assertFalse(full_auto.should_pause(state, PendingCheckpoint.REPO))

        hitl.approve(state, PendingCheckpoint.REPO, note="approved")
        self.assertFalse(hitl.should_pause(state, PendingCheckpoint.REPO))


if __name__ == "__main__":
    unittest.main()
