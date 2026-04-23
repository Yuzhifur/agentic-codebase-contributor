from __future__ import annotations

import sys
import unittest

from agentic_codebase_contributor.executor import (
    CommandRunner,
    command_matches_prefix,
    parse_command,
)


class ExecutorTests(unittest.TestCase):
    def test_parse_command_and_prefix_matching(self) -> None:
        parsed = parse_command("git status --short")
        self.assertEqual(parsed, ["git", "status", "--short"])
        self.assertTrue(command_matches_prefix(parsed, ["git", "status"]))
        self.assertFalse(command_matches_prefix(parsed, ["pytest"]))

    def test_parse_command_removes_quotes_from_python_snippets(self) -> None:
        parsed = parse_command("python -c \"print('ok')\"")

        self.assertEqual(parsed, ["python", "-c", "print('ok')"])

    def test_scrubbed_environment_removes_github_and_openai_secrets(self) -> None:
        runner = CommandRunner(
            base_env={
                "PATH": "x",
                "OPENAI_API_KEY": "secret",
                "GITHUB_TOKEN": "secret",
                "SAFE_VALUE": "keep",
            }
        )
        scrubbed = runner.scrubbed_environment()
        self.assertNotIn("OPENAI_API_KEY", scrubbed)
        self.assertNotIn("GITHUB_TOKEN", scrubbed)
        self.assertEqual(scrubbed["SAFE_VALUE"], "keep")

    def test_run_decodes_utf8_output(self) -> None:
        runner = CommandRunner()
        result = runner.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys; "
                    "sys.stdout.buffer.write(bytes.fromhex('6768206f6b20e29c93')); "
                    "sys.stderr.buffer.write(bytes.fromhex('7761726e20e29883'))"
                ),
            ]
        )

        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.stdout, "gh ok \u2713")
        self.assertEqual(result.stderr, "warn \u2603")


if __name__ == "__main__":
    unittest.main()
