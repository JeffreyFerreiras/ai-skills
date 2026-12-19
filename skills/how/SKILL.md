---
name: how
description: "Use for \"how does X work\", code walkthroughs before changing something, and placement / ownership / layering questions (\"where should this live\", \"which package owns this\", \"is this the right layer\"). Explains subsystem architecture, runtime flow, onboarding mental models. Use why for motivation."
---

# How

Explore the codebase to answer "how does X work?" questions.

If the scope is ambiguous, state your interpretation and explore. The user can redirect.

## 1. Explain

For new native assignments, check the live host catalog (`list_agent_models`
on Codex). Choose the newest compatible model for the role, tools and effort.
Honor user pins and required families. Compare versions numerically within
a family. If a preset or inherited default cannot guarantee that choice,
use a configurable agent with the exact ID, effort and original role limits.
On Codex use `fork_turns: "none"` for overrides. If you cannot verify or
honor the selection, report the limitation and follow the workflow's
fallback rules. Never silently downgrade.

Use one host-native subagent for a read-only exploration when delegation is available and permitted. Give it the user's question and the brief below. If delegation is unavailable or disallowed, do the same read-only exploration yourself:

> You are writing an architectural explanation for a senior engineer. Explore the codebase and write an explanation that a senior engineer unfamiliar with this area could read and walk away with a solid mental model. They should understand the architecture well enough to start working in it confidently. You have read-only access to the codebase.

## 2. Present

Present the explanation. If a subagent wrote it, make only light edits for clarity or context.

Adapted from [Lauren Tan's Pstack how](https://github.com/cursor/plugins/blob/7a583913eb1b8d1a0ee76753d1a2cf072e7b54f9/pstack/skills/how/SKILL.md). [MIT license](LICENSE.txt).
