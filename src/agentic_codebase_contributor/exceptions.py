"""Custom exceptions for the contributor application."""

from __future__ import annotations


class ContributorError(RuntimeError):
    """Base application error."""


class ConfigurationError(ContributorError):
    """Raised when configuration or prerequisites are invalid."""


class ApprovalRequired(ContributorError):
    """Raised when a workflow needs explicit user approval to continue."""


class IdentityMismatchError(ContributorError):
    """Raised when the saved GitHub identity no longer matches the active one."""


class CommandRejectedError(ContributorError):
    """Raised when a validation command is not allowed to run."""


class ExternalCommandError(ContributorError):
    """Raised when an external command exits unsuccessfully."""

    def __init__(
        self,
        message: str,
        *,
        command: list[str] | None = None,
        exit_code: int | None = None,
        stdout: str = "",
        stderr: str = "",
    ) -> None:
        super().__init__(message)
        self.command = command or []
        self.exit_code = exit_code
        self.stdout = stdout
        self.stderr = stderr
