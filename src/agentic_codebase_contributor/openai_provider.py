"""OpenAI-backed provider implementation."""

from __future__ import annotations

import json
import os
import re
from typing import Any
from urllib import error as urllib_error
from urllib import request as urllib_request

from .config import ProviderConfig
from .exceptions import ConfigurationError
from .models import (
    ChangePlan,
    DoctorCheck,
    GeneratedFileUpdate,
    FollowUpRecommendation,
    GeneratedPatch,
    PullRequestDraft,
    RepositorySnapshot,
    RunState,
    ScoredTarget,
)
from .provider import AgentProvider


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "update"


class OpenAIProvider(AgentProvider):
    def __init__(self, config: ProviderConfig) -> None:
        super().__init__(config)
        self.api_key = os.environ.get("OPENAI_API_KEY")

    def configuration_checks(self) -> list[DoctorCheck]:
        return [
            DoctorCheck(
                name="openai-api-key",
                ok=bool(self.api_key),
                detail="OPENAI_API_KEY is set."
                if self.api_key
                else "Set OPENAI_API_KEY to use the OpenAI provider.",
            )
        ]

    def draft_change_plan(
        self,
        *,
        target: ScoredTarget,
        snapshot: RepositorySnapshot,
    ) -> ChangePlan:
        payload = self._request_json(
            instructions=(
                "You are drafting a concrete repository change plan. "
                "Return JSON with keys: summary, rationale, files_to_inspect, "
                "validation_commands, branch_name, proposed_steps. "
                "The validation_commands value must be an array of shell command strings. "
                "Validation commands must be directly executable without shell-only syntax: "
                "do not use environment assignments, pipes, redirects, glob expansion, `||`, `&&`, `;`, or `unset`. "
                "Each validation command must exit 0 only when the intended condition is true. "
                "For content checks, prefer Python assertions over raw grep commands whose exit code can be ambiguous. "
                "The response must be valid JSON."
            ),
            prompt_payload={
                "target": target.to_dict(),
                "repository_snapshot": snapshot.to_dict(),
            },
        )
        branch_name = payload.get("branch_name") or (
            f"codex/issue-{target.issue.number}-{_slugify(target.issue.title)}"
        )
        return ChangePlan(
            summary=payload.get("summary") or target.issue.title,
            rationale=self._parse_string_list(payload.get("rationale")) or target.rationale,
            files_to_inspect=self._parse_path_list(payload.get("files_to_inspect")),
            validation_commands=self._parse_string_list(payload.get("validation_commands")),
            branch_name=branch_name,
            proposed_steps=self._parse_string_list(payload.get("proposed_steps")),
        )

    def generate_patch(
        self,
        *,
        target: ScoredTarget,
        snapshot: RepositorySnapshot,
        plan: ChangePlan,
        attempt: int = 1,
        previous_patch: GeneratedPatch | None = None,
        previous_error: str | None = None,
    ) -> GeneratedPatch:
        retry_guidance = ""
        if previous_error or previous_patch:
            retry_guidance = (
                "A previous patch attempt failed. Return a complete replacement, not an "
                "incremental correction. Prefer file_updates over a handwritten unified diff. "
                "Carefully fix the apply error and keep paths relative to the repository root."
            )
        payload = self._request_json(
            instructions=(
                "You are generating a repository patch. "
                "Return JSON with keys: summary, commit_message, patch, file_updates, touched_files, validation_commands. "
                "Prefer file_updates: an array of objects with path and content keys, where content is the complete "
                "replacement content for an existing file whose full contents are present in repository_snapshot.focused_files. "
                "If you cannot safely return file_updates, set file_updates to [] and make patch a unified diff "
                "that can be applied with `git apply` from the repository root. "
                "Use exact repository-relative paths from the snapshot and only modify files whose contents are "
                "present in repository_snapshot.focused_files. "
                "Validation commands must be directly executable without shell-only syntax: "
                "do not use environment assignments, pipes, redirects, glob expansion, `||`, `&&`, `;`, or `unset`. "
                "Each validation command must exit 0 only when the intended condition is true. "
                "For content checks, prefer Python assertions over raw grep commands whose exit code can be ambiguous. "
                "Do not wrap the patch in markdown fences. "
                "The response must be valid JSON. "
                f"{retry_guidance}"
            ),
            prompt_payload={
                "target": target.to_dict(),
                "plan": plan.to_dict(),
                "repository_snapshot": snapshot.to_dict(),
                "attempt": attempt,
                "previous_patch": previous_patch.to_dict() if previous_patch else None,
                "previous_error": previous_error,
            },
        )
        patch_text = payload.get("patch") or ""
        file_updates = self._parse_file_updates(payload.get("file_updates"))
        if not patch_text.strip() and not file_updates:
            raise ConfigurationError("OpenAI provider returned neither a patch nor file updates.")
        return GeneratedPatch(
            summary=payload.get("summary") or plan.summary,
            commit_message=payload.get("commit_message")
            or f"Resolve #{target.issue.number}: {target.issue.title}",
            patch=patch_text,
            touched_files=self._parse_path_list(payload.get("touched_files")),
            validation_commands=self._parse_string_list(payload.get("validation_commands"))
            or plan.validation_commands,
            file_updates=file_updates,
        )

    def draft_pull_request(
        self,
        *,
        target: ScoredTarget,
        plan: ChangePlan,
        patch: GeneratedPatch,
        diff_excerpt: str,
    ) -> PullRequestDraft:
        payload = self._request_json(
            instructions=(
                "You are drafting a pull request description for a GitHub contribution. "
                "Return JSON with keys: title, body, draft. "
                "The body should include a summary, validation notes, and any assumptions. "
                "The response must be valid JSON."
            ),
            prompt_payload={
                "target": target.to_dict(),
                "plan": plan.to_dict(),
                "patch": patch.to_dict(),
                "diff_excerpt": diff_excerpt[:10000],
            },
        )
        return PullRequestDraft(
            title=payload.get("title") or f"Resolve #{target.issue.number}: {target.issue.title}",
            body=payload.get("body")
            or (
                f"## Summary\n\n{plan.summary}\n\n"
                f"## Validation\n\n"
                + "\n".join(f"- `{command}`" for command in patch.validation_commands or plan.validation_commands)
            ),
            draft=bool(payload.get("draft") or False),
        )

    def draft_follow_up(
        self,
        *,
        state: RunState,
        pull_request_payload: dict[str, Any],
        check_runs: list[dict[str, Any]],
        review_comments: list[dict[str, Any]],
        issue_comments: list[dict[str, Any]],
    ) -> FollowUpRecommendation:
        payload = self._request_json(
            instructions=(
                "You are reviewing pull request follow-up status. "
                "Return JSON with keys: status_summary, action, draft_response, next_steps, should_apply_patch. "
                "The action must be one of: none, comment, patch. "
                "The response must be valid JSON."
            ),
            prompt_payload={
                "run_state": state.to_dict(),
                "pull_request": pull_request_payload,
                "check_runs": check_runs,
                "review_comments": review_comments,
                "issue_comments": issue_comments,
            },
        )
        return FollowUpRecommendation(
            status_summary=payload.get("status_summary") or "PR status refreshed.",
            action=payload.get("action") or "none",
            draft_response=payload.get("draft_response"),
            next_steps=list(payload.get("next_steps") or []),
            should_apply_patch=bool(payload.get("should_apply_patch") or False),
        )

    def _request_json(self, *, instructions: str, prompt_payload: dict[str, Any]) -> dict[str, Any]:
        if not self.api_key:
            raise ConfigurationError("OPENAI_API_KEY is required for the OpenAI provider.")

        body = {
            "model": self.config.model,
            "reasoning": {"effort": self.config.reasoning_effort},
            "instructions": instructions,
            "input": (
                "Return valid JSON for the following payload:\n"
                f"{json.dumps(prompt_payload, indent=2, ensure_ascii=True)}"
            ),
            "text": {"format": {"type": "json_object"}},
        }
        endpoint = self.config.api_base.rstrip("/") + "/responses"
        request = urllib_request.Request(
            endpoint,
            method="POST",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib_request.urlopen(request, timeout=120) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib_error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="ignore")
            raise ConfigurationError(
                f"OpenAI request failed with HTTP {error.code}: {detail}"
            ) from error
        except urllib_error.URLError as error:
            raise ConfigurationError(f"OpenAI request failed: {error}") from error

        raw_text = self._extract_output_text(payload)
        if not raw_text:
            raise ConfigurationError("OpenAI response did not contain any text output.")

        try:
            return json.loads(raw_text)
        except json.JSONDecodeError as error:
            raise ConfigurationError(
                f"OpenAI provider returned non-JSON output: {raw_text[:400]}"
            ) from error

    @staticmethod
    def _parse_file_updates(raw_updates: Any) -> list[GeneratedFileUpdate]:
        updates: list[GeneratedFileUpdate] = []
        if not isinstance(raw_updates, list):
            return updates
        for raw_update in raw_updates:
            if not isinstance(raw_update, dict):
                continue
            path = str(raw_update.get("path") or "").strip()
            content = raw_update.get("content")
            if path and isinstance(content, str):
                updates.append(GeneratedFileUpdate(path=path, content=content))
        return updates

    @staticmethod
    def _parse_path_list(raw_items: Any) -> list[str]:
        paths: list[str] = []
        if not isinstance(raw_items, list):
            return paths
        for raw_item in raw_items:
            if isinstance(raw_item, str):
                value = raw_item.strip()
            elif isinstance(raw_item, dict):
                value = str(raw_item.get("path") or raw_item.get("file") or "").strip()
            else:
                value = ""
            if value:
                paths.append(value)
        return paths

    @staticmethod
    def _parse_string_list(raw_items: Any) -> list[str]:
        values: list[str] = []
        if not isinstance(raw_items, list):
            return values
        for raw_item in raw_items:
            if isinstance(raw_item, str):
                value = raw_item.strip()
            elif isinstance(raw_item, dict):
                value = str(
                    raw_item.get("action")
                    or raw_item.get("step")
                    or raw_item.get("summary")
                    or raw_item.get("reason")
                    or ""
                ).strip()
            else:
                value = ""
            if value:
                values.append(value)
        return values

    @staticmethod
    def _extract_output_text(payload: dict[str, Any]) -> str:
        if isinstance(payload.get("output_text"), str):
            return payload["output_text"]
        texts: list[str] = []
        for item in payload.get("output") or []:
            for content in item.get("content") or []:
                if content.get("type") == "output_text":
                    texts.append(content.get("text") or "")
        return "".join(texts).strip()
