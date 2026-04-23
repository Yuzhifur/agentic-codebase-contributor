"""High-level application service."""

from __future__ import annotations

import os
from pathlib import Path
import sys

from .config import DiscoveryProfile, load_profile
from .discovery import DiscoveryService
from .executor import CommandRunner
from .github_adapter import GitHubAdapter
from .models import DoctorCheck, PendingCheckpoint, RunMode, RunState
from .provider import ProviderFactory
from .state import ApplicationPaths, StateStore
from .workflow import FullAutoWorkflow, HitlWorkflow
from .workspace import WorkspaceManager


class ContributorApplication:
    def __init__(self, *, root: Path | None = None) -> None:
        self.paths = ApplicationPaths.from_root((root or Path.cwd()).resolve())
        self.runner = CommandRunner(base_env=self._base_environment())
        self.store = StateStore(self.paths)
        self.github = GitHubAdapter(self.runner)
        self.discovery = DiscoveryService(self.github)
        self.workspaces = WorkspaceManager(self.paths, self.runner)

    def doctor(self, profile_path: str | Path | None = None) -> list[DoctorCheck]:
        version_text = (
            f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        )
        executable = str(Path(sys.executable).resolve())
        checks = [
            DoctorCheck(
                name="python",
                ok=sys.version_info >= (3, 11),
                detail=(
                    f"Running Python {version_text} from {executable}."
                    if sys.version_info >= (3, 11)
                    else (
                        f"Running Python {version_text} from {executable}. "
                        "Python 3.11+ is required. On Windows, prefer `py -3.11`."
                    )
                ),
            )
        ]
        checks.extend(self.github.doctor_checks())

        if profile_path is not None:
            profile = load_profile(profile_path)
            provider = ProviderFactory.create(profile.provider)
            checks.extend(provider.configuration_checks())
        return checks

    def run(self, *, profile_path: str | Path, mode: RunMode) -> RunState:
        profile = load_profile(profile_path)
        workflow = self._build_workflow(profile, mode=mode)
        return workflow.start(profile_path=str(Path(profile_path).resolve()))

    def resume(
        self,
        *,
        run_id: str,
        approve: PendingCheckpoint | None = None,
    ) -> RunState:
        state = self.store.load(run_id)
        profile = load_profile(state.profile_path)
        workflow = self._build_workflow(profile, mode=state.mode)
        return workflow.resume(run_id, approve=approve)

    def status(self, *, run_id: str) -> RunState:
        return self.store.load(run_id)

    def _build_workflow(
        self,
        profile: DiscoveryProfile,
        *,
        mode: RunMode,
    ):
        workflow_class = HitlWorkflow if mode is RunMode.HITL else FullAutoWorkflow
        return workflow_class(
            profile=profile,
            store=self.store,
            github=self.github,
            discovery=self.discovery,
            provider=ProviderFactory.create(profile.provider),
            workspaces=self.workspaces,
            runner=self.runner,
        )

    @staticmethod
    def _base_environment() -> dict[str, str]:
        env = dict(os.environ)
        executable_dir = str(Path(sys.executable).resolve().parent)
        path_key = next((key for key in env if key.upper() == "PATH"), "PATH")
        path_entries = env.get(path_key, "").split(os.pathsep) if env.get(path_key) else []
        if executable_dir not in path_entries:
            env[path_key] = os.pathsep.join([executable_dir, *path_entries])
        return env
