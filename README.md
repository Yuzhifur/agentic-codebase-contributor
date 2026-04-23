# Agentic Codebase Contributor

`agentic-codebase-contributor` is a Python CLI MVP for discovering public GitHub contribution targets, proposing a change, validating it in a managed workspace, forking the upstream repository, and opening a pull request under the current authenticated GitHub account.

## Prerequisites

- Python 3.11 or newer
- Git
- GitHub CLI (`gh`) authenticated against the GitHub account you want to contribute with
- Git identity configured with `git config --global user.name` and `git config --global user.email`
- `OPENAI_API_KEY` when using the bundled OpenAI provider

## Install

Windows PowerShell, recommended when multiple Python versions are installed:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\bootstrap.ps1
```

Manual setup:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e .
gh auth status
```

Avoid relying on a bare `python` command on Windows when several Python versions are installed. Use `py -3.11` or the checked-in `.venv` explicitly.

## Quick Start

1. Copy [profiles/example.toml](/D:/Autocontributor/agentic-codebase-contributor/profiles/example.toml) and adjust the discovery filters and runtime limits.
2. Run `.\.venv\Scripts\contributor.exe doctor --profile profiles/example.toml`.
3. Start a contribution run:

```powershell
.\.venv\Scripts\contributor.exe run --profile profiles/example.toml --mode hitl
```

4. Inspect the paused run:

```powershell
.\.venv\Scripts\contributor.exe status --run-id <run-id>
```

5. Resume after each human approval checkpoint:

```powershell
.\.venv\Scripts\contributor.exe resume --run-id <run-id> --approve repo
.\.venv\Scripts\contributor.exe resume --run-id <run-id> --approve plan
.\.venv\Scripts\contributor.exe resume --run-id <run-id> --approve pr
```

## Commands

- `contributor doctor --profile <file>` checks Python, Git, GitHub CLI, Git identity, `gh` authentication, and provider configuration.
- `contributor run --profile <file> --mode hitl|full-auto` starts a new contribution workflow.
- `contributor resume --run-id <id> [--approve repo|plan|pr]` resumes a paused workflow or refreshes PR follow-up state.
- `contributor status --run-id <id>` shows the current saved workflow state.

## State Layout

The CLI stores run state and managed workspaces under `.contributor-state/` in the current project root:

- `.contributor-state/runs/<run-id>.json`
- `.contributor-state/workspaces/<run-id>/repo`

## Notes

- Only public repositories are supported in the MVP.
- Fork plus pull request is the only supported publish path.
- `hitl` and `full-auto` are separate workflow classes with explicit checkpoint behavior.
- The `deep-research-report.md` file is treated as reference material only.
- In restricted runners or sandboxes, `gh auth status` can fail because `%APPDATA%\\GitHub CLI\\config.yml` is not readable. Run the CLI in a normal terminal or provide `GH_TOKEN`.
