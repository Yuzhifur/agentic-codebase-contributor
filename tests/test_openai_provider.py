from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from agentic_codebase_contributor.config import ProviderConfig
from agentic_codebase_contributor.models import ChangePlan, RepositorySnapshot
from agentic_codebase_contributor.openai_provider import OpenAIProvider
from tests.helpers import make_scored_target


class FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self) -> bytes:
        return json.dumps({"output_text": "{}"}).encode("utf-8")


class OpenAIProviderTests(unittest.TestCase):
    def test_request_json_mentions_json_in_input_when_using_json_object_format(self) -> None:
        captured_body = {}

        def fake_urlopen(request, timeout):
            captured_body.update(json.loads(request.data.decode("utf-8")))
            return FakeResponse()

        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}):
            provider = OpenAIProvider(ProviderConfig())
            with mock.patch(
                "agentic_codebase_contributor.openai_provider.urllib_request.urlopen",
                side_effect=fake_urlopen,
            ):
                provider._request_json(
                    instructions="Return JSON.",
                    prompt_payload={"example": "value"},
                )

        self.assertEqual(captured_body["text"]["format"]["type"], "json_object")
        self.assertIn("JSON", captured_body["input"])
        self.assertIn('"example": "value"', captured_body["input"])

    def test_generate_patch_accepts_structured_file_updates_without_diff(self) -> None:
        provider = OpenAIProvider(ProviderConfig())
        target = make_scored_target(clone_url="https://github.com/octocat/demo-repo.git")
        plan = ChangePlan(
            summary="Update README.",
            rationale=[],
            files_to_inspect=["README.md"],
            validation_commands=["git status --short"],
            branch_name="codex/readme",
            proposed_steps=[],
        )
        snapshot = RepositorySnapshot(focused_files={"README.md": "Hello\n"})

        with mock.patch.object(
            provider,
            "_request_json",
            return_value={
                "summary": "Update README.",
                "commit_message": "Update README",
                "patch": "",
                "file_updates": [
                    {
                        "path": "README.md",
                        "content": "Hello\n\nStructured note.\n",
                    }
                ],
                "validation_commands": ["git status --short"],
            },
        ):
            patch = provider.generate_patch(target=target, snapshot=snapshot, plan=plan)

        self.assertEqual(patch.patch, "")
        self.assertEqual(len(patch.file_updates), 1)
        self.assertEqual(patch.file_updates[0].path, "README.md")
        self.assertEqual(patch.file_updates[0].content, "Hello\n\nStructured note.\n")

    def test_draft_change_plan_normalizes_structured_list_items(self) -> None:
        provider = OpenAIProvider(ProviderConfig())
        target = make_scored_target(clone_url="https://github.com/octocat/demo-repo.git")
        snapshot = RepositorySnapshot(focused_files={"README.md": "Hello\n"})

        with mock.patch.object(
            provider,
            "_request_json",
            return_value={
                "summary": "Update README.",
                "rationale": [{"reason": "Low risk docs change."}],
                "files_to_inspect": [
                    {"path": "README.md", "reason": "Primary target."},
                    "CONTRIBUTING.md",
                ],
                "validation_commands": ["git status --short"],
                "branch_name": "codex/readme",
                "proposed_steps": [{"step": 1, "action": "Edit README."}],
            },
        ):
            plan = provider.draft_change_plan(target=target, snapshot=snapshot)

        self.assertEqual(plan.rationale, ["Low risk docs change."])
        self.assertEqual(plan.files_to_inspect, ["README.md", "CONTRIBUTING.md"])
        self.assertEqual(plan.proposed_steps, ["Edit README."])


if __name__ == "__main__":
    unittest.main()
