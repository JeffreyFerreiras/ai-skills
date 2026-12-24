---
name: how
description: "Use for \"how does X work\", code walkthroughs before changing something, and placement / ownership / layering questions (\"where should this live\", \"which package owns this\", \"is this the right layer\"). Explains subsystem architecture, runtime flow, onboarding mental models. Use why for motivation."
---

# How

Explore the codebase to answer "how does X work?" questions.

If the scope is ambiguous, state your interpretation and explore. The user can redirect.

## 1. Explain

Give each new native agent the newest model that supports its role, tools and
effort. Honor any model, effort or family the user named. Choose from what this
host lists: a catalog tool such as Codex's `list_agent_models`, or the model
options on the agent tool, as in Claude Code. A listed family alias such as
`opus` is a valid choice unless the user pinned an exact version. Compare
versions numerically within a family. On Claude, use Fable only when the user
selects it, and default Opus to `medium` effort.

If a preset or inherited default would use an older model, set the model and
effort on a configurable agent and keep the role's limits. Start it without this
conversation's history: `fork_turns: "none"` on Codex, or any agent type except
`fork` in Claude Code. If the host cannot confirm or honor the choice, say so
and follow this workflow's fallback rules. Never downgrade silently.

Use one host-native subagent for a read-only exploration when delegation is available and permitted. Give it the user's question and the brief below. If delegation is unavailable or disallowed, do the same read-only exploration yourself:

> You are writing an architectural explanation for a senior engineer. Explore the codebase and write an explanation that a senior engineer unfamiliar with this area could read and walk away with a solid mental model. They should understand the architecture well enough to start working in it confidently. You have read-only access to the codebase.

## 2. Present

Present the explanation. If a subagent wrote it, make only light edits for clarity or context.

Adapted from [Lauren Tan's Pstack how](https://github.com/cursor/plugins/blob/7a583913eb1b8d1a0ee76753d1a2cf072e7b54f9/pstack/skills/how/SKILL.md). [MIT license](LICENSE.txt).
