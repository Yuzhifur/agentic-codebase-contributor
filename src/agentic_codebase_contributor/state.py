"""Persistent state storage and application paths."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import json
from pathlib import Path
import uuid

from .models import CheckpointRecord, PendingCheckpoint, RunMode, RunPhase, RunState


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(slots=True)
class ApplicationPaths:
    root: Path
    state_dir: Path
    runs_dir: Path
    workspaces_dir: Path

    @classmethod
    def from_root(cls, root: Path) -> "ApplicationPaths":
        state_dir = root / ".contributor-state"
        return cls(
            root=root,
            state_dir=state_dir,
            runs_dir=state_dir / "runs",
            workspaces_dir=state_dir / "workspaces",
        )


class StateStore:
    def __init__(self, paths: ApplicationPaths) -> None:
        self.paths = paths
        self.paths.state_dir.mkdir(parents=True, exist_ok=True)
        self.paths.runs_dir.mkdir(parents=True, exist_ok=True)
        self.paths.workspaces_dir.mkdir(parents=True, exist_ok=True)

    def run_file(self, run_id: str) -> Path:
        return self.paths.runs_dir / f"{run_id}.json"

    def workspace_dir(self, run_id: str) -> Path:
        return self.paths.workspaces_dir / run_id

    def create_run(self, *, mode: RunMode, profile_path: Path, viewer_login: str) -> RunState:
        run_id = uuid.uuid4().hex[:12]
        now = utc_now_iso()
        approvals = {
            checkpoint.value: CheckpointRecord()
            for checkpoint in (
                PendingCheckpoint.REPO,
                PendingCheckpoint.PLAN,
                PendingCheckpoint.PR,
            )
        }
        state = RunState(
            run_id=run_id,
            mode=mode,
            phase=RunPhase.DISCOVERY,
            profile_path=str(profile_path.resolve()),
            viewer_login=viewer_login,
            created_at=now,
            updated_at=now,
            workspace_path=str(self.workspace_dir(run_id) / "repo"),
            approvals=approvals,
        )
        self.save(state)
        return state

    def save(self, state: RunState) -> None:
        state.updated_at = utc_now_iso()
        path = self.run_file(state.run_id)
        temp_path = path.with_suffix(".tmp")
        temp_path.write_text(json.dumps(state.to_dict(), indent=2, sort_keys=True), encoding="utf-8")
        temp_path.replace(path)

    def load(self, run_id: str) -> RunState:
        path = self.run_file(run_id)
        if not path.exists():
            raise FileNotFoundError(f"Unknown run id: {run_id}")
        data = json.loads(path.read_text(encoding="utf-8"))
        return RunState.from_dict(data)
