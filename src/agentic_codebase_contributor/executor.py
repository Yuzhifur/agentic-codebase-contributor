"""Command execution helpers with secret scrubbing."""

from __future__ import annotations

from dataclasses import dataclass
import locale
import os
from pathlib import Path
import shlex
import subprocess
from typing import Mapping, Sequence

from .exceptions import ExternalCommandError

SENSITIVE_ENV_KEYS = {
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "GITHUB_PAT",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "OPENAI_ORG_ID",
    "OPENAI_PROJECT",
    "AZURE_OPENAI_API_KEY",
}


@dataclass(slots=True)
class CommandResult:
    command: list[str]
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool = False


def parse_command(command: str | Sequence[str]) -> list[str]:
    if isinstance(command, str):
        return shlex.split(command, posix=(os.name != "nt"))
    return list(command)


def command_matches_prefix(command: Sequence[str], prefix: Sequence[str]) -> bool:
    command_list = list(command)
    prefix_list = list(prefix)
    if len(command_list) < len(prefix_list):
        return False
    return command_list[: len(prefix_list)] == prefix_list


def decode_command_output(data: bytes | str | None) -> str:
    if data is None:
        return ""
    if isinstance(data, str):
        return data
    if not data:
        return ""

    encodings: list[str] = []
    for encoding in ("utf-8", locale.getpreferredencoding(False)):
        if encoding and encoding not in encodings:
            encodings.append(encoding)

    for encoding in encodings:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue

    return data.decode(encodings[0] if encodings else "utf-8", errors="replace")


class CommandRunner:
    def __init__(self, base_env: Mapping[str, str] | None = None) -> None:
        self.base_env = dict(base_env or os.environ)

    def scrubbed_environment(self) -> dict[str, str]:
        env = dict(self.base_env)
        for key in list(env):
            upper = key.upper()
            if upper in SENSITIVE_ENV_KEYS or upper.endswith("_TOKEN") or upper.endswith("_SECRET"):
                env.pop(key, None)
            elif upper.startswith("OPENAI_") or upper.startswith("GITHUB_") or upper.startswith("GH_"):
                env.pop(key, None)
        return env

    def run(
        self,
        command: str | Sequence[str],
        *,
        cwd: str | Path | None = None,
        timeout: int | None = None,
        env: Mapping[str, str] | None = None,
        scrub_secrets: bool = False,
        input_text: str | None = None,
    ) -> CommandResult:
        argv = parse_command(command)
        command_env = self.scrubbed_environment() if scrub_secrets else dict(self.base_env)
        if env:
            command_env.update(env)

        try:
            input_bytes = input_text.encode("utf-8") if input_text is not None else None
            completed = subprocess.run(
                argv,
                cwd=str(cwd) if cwd else None,
                env=command_env,
                capture_output=True,
                text=False,
                input=input_bytes,
                timeout=timeout,
                check=False,
            )
            return CommandResult(
                command=argv,
                exit_code=completed.returncode,
                stdout=decode_command_output(completed.stdout),
                stderr=decode_command_output(completed.stderr),
            )
        except FileNotFoundError as error:
            return CommandResult(
                command=argv,
                exit_code=127,
                stdout="",
                stderr=str(error),
            )
        except subprocess.TimeoutExpired as error:
            return CommandResult(
                command=argv,
                exit_code=None,
                stdout=decode_command_output(error.stdout),
                stderr=decode_command_output(error.stderr),
                timed_out=True,
            )

    def run_checked(
        self,
        command: str | Sequence[str],
        *,
        cwd: str | Path | None = None,
        timeout: int | None = None,
        env: Mapping[str, str] | None = None,
        scrub_secrets: bool = False,
        input_text: str | None = None,
    ) -> CommandResult:
        result = self.run(
            command,
            cwd=cwd,
            timeout=timeout,
            env=env,
            scrub_secrets=scrub_secrets,
            input_text=input_text,
        )
        if result.timed_out or result.exit_code not in (0, None):
            raise ExternalCommandError(
                f"Command failed: {' '.join(result.command)}",
                command=result.command,
                exit_code=result.exit_code,
                stdout=result.stdout,
                stderr=result.stderr,
            )
        return result
