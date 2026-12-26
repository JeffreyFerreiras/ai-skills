---
name: how
description: Use only on explicit request for the How skill or a call from an authorized workflow such as Teach. Walk through current code, runtime flow, architecture, package ownership and where responsibilities belong. Leave design history to Why and failure diagnosis to root-cause-analysis.
---

# How

Explore the codebase to answer "how does X work?" questions.

If the scope is ambiguous, state your interpretation and explore. The user can redirect.

## 1. Explain

When permitted and available, delegate one read-only exploration to a native
agent. Otherwise explore read-only yourself.

Honor user model, family and effort pins. From the host's agent options or
catalog (`list_agent_models` on Codex), pick the newest model supporting the
role, tools and effort. Compare versions numerically within each family.
Listed aliases like `opus` suffice unless a version is pinned. On Claude,
default Opus to `medium` and use Fable only on user request.

If presets or defaults conflict, set model and effort on a configurable
read-only agent with fresh context (`fork_turns: "none"` on Codex, non-`fork`
on Claude Code). If the host cannot confirm or honor the choice, report it
and explore locally without delegation.

Use the user's question and this brief:

> You are writing an architectural explanation for a senior engineer. Explore the codebase and write an explanation that a senior engineer unfamiliar with this area could read and walk away with a solid mental model. They should understand the architecture well enough to start working in it confidently. You have read-only access to the codebase.

## 2. Present

Present the explanation. If a subagent wrote it, make only light edits for clarity or context.

Adapted from [Lauren Tan's Pstack how](https://github.com/cursor/plugins/blob/7a583913eb1b8d1a0ee76753d1a2cf072e7b54f9/pstack/skills/how/SKILL.md). [MIT license](LICENSE.txt).
