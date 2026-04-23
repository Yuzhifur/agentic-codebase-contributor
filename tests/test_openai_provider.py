from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from agentic_codebase_contributor.config import ProviderConfig
from agentic_codebase_contributor.openai_provider import OpenAIProvider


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


if __name__ == "__main__":
    unittest.main()
