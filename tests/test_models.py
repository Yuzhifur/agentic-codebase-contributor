from __future__ import annotations

import unittest

from agentic_codebase_contributor.models import ChangePlan


class ModelTests(unittest.TestCase):
    def test_change_plan_from_dict_normalizes_structured_items(self) -> None:
        plan = ChangePlan.from_dict(
            {
                "summary": "Update README.",
                "rationale": [{"reason": "Low risk."}],
                "files_to_inspect": [{"path": "README.md"}, "docs/index.rst"],
                "validation_commands": ["python -m compileall pade"],
                "branch_name": "codex/readme",
                "proposed_steps": [{"step": 1, "action": "Edit README."}],
            }
        )

        self.assertEqual(plan.rationale, ["Low risk."])
        self.assertEqual(plan.files_to_inspect, ["README.md", "docs/index.rst"])
        self.assertEqual(plan.proposed_steps, ["Edit README."])


if __name__ == "__main__":
    unittest.main()
