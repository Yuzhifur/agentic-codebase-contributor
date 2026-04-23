from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest

from agentic_codebase_contributor.app import ContributorApplication


class ContributorApplicationTests(unittest.TestCase):
    def test_runner_path_includes_current_python_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            app = ContributorApplication(root=Path(temp_dir))

        path_value = app.runner.base_env.get("PATH") or app.runner.base_env.get("Path") or ""
        path_entries = path_value.split(os.pathsep)

        self.assertIn(str(Path(sys.executable).resolve().parent), path_entries)


if __name__ == "__main__":
    unittest.main()
