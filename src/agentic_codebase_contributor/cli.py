"""Command-line interface."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .app import ContributorApplication
from .models import PendingCheckpoint, RunMode, RunState


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="contributor")
    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor = subparsers.add_parser("doctor", help="Check prerequisites and provider configuration.")
    doctor.add_argument("--profile", type=Path, required=False)

    run = subparsers.add_parser("run", help="Start a new contribution workflow.")
    run.add_argument("--profile", type=Path, required=True)
    run.add_argument("--mode", choices=[mode.value for mode in RunMode], required=True)

    resume = subparsers.add_parser("resume", help="Resume a saved workflow.")
    resume.add_argument("--run-id", required=True)
    resume.add_argument(
        "--approve",
        choices=[checkpoint.value for checkpoint in PendingCheckpoint],
        required=False,
    )

    status = subparsers.add_parser("status", help="Show saved workflow state.")
    status.add_argument("--run-id", required=True)

    return parser


def render_state(state: RunState) -> str:
    return json.dumps(state.to_dict(), indent=2, sort_keys=True)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    app = ContributorApplication()

    if args.command == "doctor":
        checks = app.doctor(profile_path=args.profile)
        for check in checks:
            status = "OK" if check.ok else "FAIL"
            print(f"[{status}] {check.name}: {check.detail}")
        return 0 if all(check.ok for check in checks) else 1

    if args.command == "run":
        state = app.run(profile_path=args.profile, mode=RunMode(args.mode))
        print(render_state(state))
        return 0 if state.last_error is None else 1

    if args.command == "resume":
        checkpoint = PendingCheckpoint(args.approve) if args.approve else None
        state = app.resume(run_id=args.run_id, approve=checkpoint)
        print(render_state(state))
        return 0 if state.last_error is None else 1

    if args.command == "status":
        state = app.status(run_id=args.run_id)
        print(render_state(state))
        return 0

    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
