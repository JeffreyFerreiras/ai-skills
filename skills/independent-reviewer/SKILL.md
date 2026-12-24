---
name: independent-reviewer
description: Spawn a fresh, non-author subagent to review completed work or a specified diff or artifact when the user asks for an independent agent review. Do not use for an ordinary solo review or a write-and-repair loop.
---

# Independent Reviewer

Use this skill when the user explicitly asks for a subagent, second agent, or independent reviewer.
The reviewer gives a read-only assessment; this skill does not authorize repairs.

1. Resolve the review target from the user's request. If none is named, use the changes from the
   active task. Check repository instructions and status, identify the exact diff, commit range, or
   artifact, and exclude unrelated changes. Wait until the author has stopped editing before review.
2. Choose the newest model that supports the review tools and effort from what this host lists:
   a catalog tool such as Codex's `list_agent_models`, or the model options on the agent tool, as
   in Claude Code. A listed family alias such as `opus` is a valid choice unless the user pinned an
   exact version. Honor user model and effort pins independently. For a requested family, compare
   compatible versions numerically. On Claude, use Fable only when the user selects it, and default
   Opus to `medium` effort. Otherwise default to the caller's effort.
   Spawn one fresh reviewer on a configurable agent with that model and effort, and without this
   conversation's history: `fork_turns: "none"` on Codex, or any agent type except `fork` in
   Claude Code. Avoid fixed roles or inheritance that would change either setting.
   If the host lists no models or cannot honor the choice, report the limitation and
   state that independent review did not occur.
3. Give the reviewer the target location and scope, intended behavior or acceptance criteria,
   relevant repository constraints, and available validation results. Do not supply the author's
   reasoning, a preferred verdict, or a prior review conclusion. Instruct the reviewer to inspect
   surrounding context as needed, make no edits, and spawn no further agents.
4. Request actionable findings with severity, location, triggering condition, impact, and a focused
   remedy. Require an explicit statement when no findings remain, plus any unresolved questions or
   validation limits. Wait for completion and report the reviewer's result faithfully, distinguishing
   its findings from your own judgment. Do not claim that tests or live behavior were independently
   verified unless the reviewer actually checked them.
   The review gate passes only when no actionable findings or blocking evidence gaps remain;
   unresolved findings, incomplete review, or an unavailable reviewer never count as approval.

If the user asks for fixes after the review, treat that as a separate implementation request.
