from __future__ import annotations

import tempfile
from pathlib import Path
import unittest

from agentic_codebase_contributor.models import PendingCheckpoint, RunMode, RunPhase
from agentic_codebase_contributor.state import ApplicationPaths, StateStore


class StateStoreTests(unittest.TestCase):
    def test_round_trip_persists_nested_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            paths = ApplicationPaths.from_root(Path(temp_dir))
            store = StateStore(paths)
            profile_path = Path(temp_dir) / "profile.toml"
            profile_path.write_text('name = "demo"\n[discovery]\nkeywords = ["a"]\n', encoding="utf-8")

            state = store.create_run(
                mode=RunMode.HITL,
                profile_path=profile_path,
                viewer_login="alice",
            )
            state.phase = RunPhase.PLAN_APPROVAL
            state.pending_checkpoint = PendingCheckpoint.PLAN
            store.save(state)

            loaded = store.load(state.run_id)

        self.assertEqual(loaded.run_id, state.run_id)
        self.assertEqual(loaded.phase, RunPhase.PLAN_APPROVAL)
        self.assertEqual(loaded.pending_checkpoint, PendingCheckpoint.PLAN)
        self.assertEqual(loaded.viewer_login, "alice")


if __name__ == "__main__":
    unittest.main()
