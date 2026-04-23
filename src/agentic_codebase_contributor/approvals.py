"""Approval checkpoint policy handling."""

from __future__ import annotations

from .models import CheckpointRecord, PendingCheckpoint, RunMode, RunState
from .state import utc_now_iso


class ApprovalPolicy:
    def __init__(self, mode: RunMode) -> None:
        self.mode = mode
        self.required_checkpoints = (
            {PendingCheckpoint.REPO, PendingCheckpoint.PLAN, PendingCheckpoint.PR}
            if mode is RunMode.HITL
            else set()
        )

    def requires(self, checkpoint: PendingCheckpoint) -> bool:
        return checkpoint in self.required_checkpoints

    def is_approved(self, state: RunState, checkpoint: PendingCheckpoint) -> bool:
        record = state.approvals.get(checkpoint.value) or CheckpointRecord()
        return record.approved

    def approve(
        self,
        state: RunState,
        checkpoint: PendingCheckpoint,
        *,
        note: str | None = None,
    ) -> None:
        state.approvals[checkpoint.value] = CheckpointRecord(
            approved=True,
            approved_at=utc_now_iso(),
            note=note,
        )

    def should_pause(self, state: RunState, checkpoint: PendingCheckpoint) -> bool:
        return self.requires(checkpoint) and not self.is_approved(state, checkpoint)
