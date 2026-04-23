from __future__ import annotations

import tempfile
from pathlib import Path
import unittest

from agentic_codebase_contributor.config import load_profile


class ConfigTests(unittest.TestCase):
    def test_load_profile_parses_expected_sections(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            profile_path = Path(temp_dir) / "profile.toml"
            profile_path.write_text(
                "\n".join(
                    [
                        'name = "demo"',
                        "",
                        "[discovery]",
                        'keywords = ["python agents"]',
                        'topics = ["automation"]',
                        'languages = ["Python"]',
                        "repo_limit = 3",
                        "issue_limit = 4",
                        'risk_strategy = "prefer-small"',
                        "minimum_score = 0.5",
                        "",
                        "[provider]",
                        'name = "openai"',
                        'model = "gpt-5.4"',
                        "",
                        "[runtime]",
                        "command_timeout_seconds = 120",
                        "max_patch_attempts = 2",
                        "",
                        "[validation]",
                        'safe_command_prefixes = ["pytest", "git status --short"]',
                    ]
                ),
                encoding="utf-8",
            )

            profile = load_profile(profile_path)

        self.assertEqual(profile.name, "demo")
        self.assertEqual(profile.repo_limit, 3)
        self.assertEqual(profile.issue_limit, 4)
        self.assertEqual(profile.risk_strategy, "prefer-small")
        self.assertEqual(profile.provider.model, "gpt-5.4")
        self.assertEqual(profile.runtime.command_timeout_seconds, 120)
        self.assertEqual(profile.safe_command_prefixes[0], "pytest")
        self.assertEqual(profile.allowed_command_prefixes[1], ["git", "status", "--short"])


if __name__ == "__main__":
    unittest.main()
