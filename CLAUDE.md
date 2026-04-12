# Agentic Codebase Contributor

## Purpose
This repository builds an agent that makes end-to-end contributions to public GitHub codebases under the current user's GitHub account.

The intended loop is:
1. discover candidate repositories,
2. select a suitable issue or contribution opportunity,
3. understand the codebase and propose a change,
4. implement and validate the change,
5. fork the repository,
6. open a pull request, and
7. follow up on CI, review comments, and subsequent revisions until the contribution reaches a natural stopping point.

This file is a top-level operating contract for agents working on this repository. It is not a public README.

## Operating Modes
The system must support two execution modes:

### 1. Human-in-the-loop mode
This is the default mode.

The agent must ask for user confirmation before:
- selecting the target repository and issue,
- committing to a concrete modification plan, and
- opening the final pull request.

### 2. Full-auto mode
In this mode, the agent may execute the full contribution loop without waiting for approval at those checkpoints.

The codebase should keep these two modes explicit rather than mixing them through ad hoc conditionals.

## Repository Discovery Strategy
Repository discovery should use a two-stage process.

### Stage 1: Narrow the search space
Start by filtering repositories with semantic keywords, topic hints, or user preferences.

Examples:
- "LLM frameworks"
- "developer tools"
- "Python agents"

### Stage 2: Rank contribution targets
After narrowing the candidate set, prioritize repositories and issues using signals such as:
- presence of open issues or clearly scoped contribution opportunities,
- repository activity and evidence of ongoing maintenance,
- signs that outside contributions are accepted,
- likelihood that the issue is understandable and actionable by an agent, and
- expected change scope and integration risk.

Preference for smaller or lower-risk issues should be a controllable strategy option, not a hard-coded global rule.

## Safety and Permission Boundaries
The system should assume:
- only public repositories are in scope,
- actions are performed only under the current user's authorized GitHub account, and
- contributions are submitted through fork plus pull request by default.

The agent should not assume direct write access to upstream repositories.

## Success Criteria
The project should be evaluated on both capability and quality.

Capability goals:
- discover suitable public repositories,
- identify plausible contribution targets,
- produce working code changes,
- validate those changes with reasonable checks,
- create forks and pull requests, and
- continue through review and CI follow-up when needed.

Quality goals:
- choose opportunities with a realistic chance of acceptance,
- keep changes understandable and appropriately scoped,
- produce clear plans and PR descriptions, and
- avoid unsafe, noisy, or low-value contributions.

## Current Status
The repository is in an early stage. Core direction is defined, but the full contribution loop is still being built out.

## Near-Term Milestones
- Define the internal architecture for the end-to-end contribution loop.
- Implement explicit support for human-in-the-loop and full-auto modes.
- Build repository discovery and ranking around the two-stage search strategy.
- Add PR follow-up handling for CI failures, review comments, and revision tracking.
