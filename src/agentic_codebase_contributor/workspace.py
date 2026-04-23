"""Managed workspace operations for target repositories."""

from __future__ import annotations

from pathlib import Path

from .exceptions import ConfigurationError
from .executor import CommandRunner
from .models import RepositorySnapshot
from .state import ApplicationPaths


class WorkspaceManager:
    def __init__(self, paths: ApplicationPaths, runner: CommandRunner) -> None:
        self.paths = paths
        self.runner = runner

    def prepare(self, run_id: str, clone_url: str) -> Path:
        workspace_dir = self.paths.workspaces_dir / run_id
        workspace_dir.mkdir(parents=True, exist_ok=True)
        repo_dir = workspace_dir / "repo"
        if not repo_dir.exists():
            self.runner.run_checked(
                ["git", "clone", "--depth", "1", clone_url, "repo"],
                cwd=workspace_dir,
                timeout=300,
            )
        return repo_dir

    def ensure_branch(self, repo_dir: Path, branch_name: str) -> None:
        self.runner.run_checked(
            ["git", "checkout", "-B", branch_name],
            cwd=repo_dir,
            timeout=30,
        )

    def apply_patch(self, repo_dir: Path, patch: str) -> None:
        if not patch.strip():
            raise ConfigurationError("Generated patch was empty.")
        self.runner.run_checked(
            ["git", "apply", "--whitespace=nowarn", "-"],
            cwd=repo_dir,
            timeout=30,
            input_text=patch,
        )

    def build_snapshot(
        self,
        repo_dir: Path,
        *,
        focused_files: list[str] | None = None,
        diff_excerpt: str = "",
    ) -> RepositorySnapshot:
        tree_output = self.runner.run(
            ["git", "ls-files"],
            cwd=repo_dir,
            timeout=30,
        )
        tree_overview = [line for line in tree_output.stdout.splitlines()[:200] if line]

        readme_excerpt = ""
        for name in ("README.md", "README.rst", "README.txt", "readme.md"):
            readme_path = repo_dir / name
            if readme_path.exists():
                readme_excerpt = readme_path.read_text(encoding="utf-8", errors="ignore")[:4000]
                break

        focused_contents: dict[str, str] = {}
        for relative_path in focused_files or []:
            candidate = (repo_dir / relative_path).resolve()
            if not str(candidate).startswith(str(repo_dir.resolve())):
                continue
            if candidate.is_file():
                focused_contents[relative_path] = candidate.read_text(
                    encoding="utf-8",
                    errors="ignore",
                )[:12000]

        return RepositorySnapshot(
            tree_overview=tree_overview,
            readme_excerpt=readme_excerpt,
            focused_files=focused_contents,
            diff_excerpt=diff_excerpt[:12000],
        )

    def diff(self, repo_dir: Path) -> str:
        result = self.runner.run(
            ["git", "diff", "--", "."],
            cwd=repo_dir,
            timeout=30,
        )
        return result.stdout

    def has_changes(self, repo_dir: Path) -> bool:
        result = self.runner.run(
            ["git", "status", "--porcelain"],
            cwd=repo_dir,
            timeout=30,
        )
        return bool(result.stdout.strip())

    def ensure_remote(self, repo_dir: Path, name: str, url: str) -> None:
        probe = self.runner.run(["git", "remote", "get-url", name], cwd=repo_dir, timeout=10)
        if probe.exit_code == 0:
            self.runner.run_checked(
                ["git", "remote", "set-url", name, url],
                cwd=repo_dir,
                timeout=10,
            )
        else:
            self.runner.run_checked(
                ["git", "remote", "add", name, url],
                cwd=repo_dir,
                timeout=10,
            )

    def commit_all(self, repo_dir: Path, message: str) -> None:
        self.runner.run_checked(["git", "add", "--all"], cwd=repo_dir, timeout=30)
        self.runner.run_checked(["git", "commit", "-m", message], cwd=repo_dir, timeout=60)

    def push(self, repo_dir: Path, remote: str, branch_name: str) -> None:
        self.runner.run_checked(
            ["git", "push", "--set-upstream", remote, branch_name],
            cwd=repo_dir,
            timeout=300,
        )

    def head_sha(self, repo_dir: Path) -> str:
        result = self.runner.run_checked(["git", "rev-parse", "HEAD"], cwd=repo_dir, timeout=10)
        return result.stdout.strip()
