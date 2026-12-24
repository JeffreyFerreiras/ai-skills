---
name: review-panel
description: Run an eight-role independent read-only review panel with merged evidence. Use for an explicit panel request or a panel stage delegated by an authorized workflow. Do not use for ordinary solo reviews or as an implementation workflow.
---
# Review panel

Use this for an explicit panel request or an authorized workflow's review stage.
The panel is read-only. It grants no repair, publication, profile change or extra
approval gate. Only a separately authorized verifier may run focused checks, in
disposable locations.

The Supervisor verifies and reconciles evidence. It never votes or repairs. Unless
the user narrows the scope, assign eight fresh independent reviewers: code quality,
architecture, naming, bug hunting, regression, logic, counterexamples and validation
audit. Read [role contracts](references/reviewer-contracts.md) and
[persistence](references/persistence.md). Before using OpenCode workers, also read
[dispatch](references/opencode-dispatch.md).

## Choose the models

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

Never replace a user's pinned model, native or Muse. A role with no usable reviewer
stays uncovered, and the other roles continue.

## Freeze the target

Record the workspace, base, head, review revision, scope, allowed paths, tree status
and hashes of mutable evidence. If there is a separate integration target, resolve
it to its live commit and add that as a named input.

Give every first-pass reviewer the same frozen identity, intent and raw evidence.
Leave out author arguments, existing findings and preferred outcomes. State the
boundaries, focus, stop conditions and report format, and prohibit further
delegation unless authorized. Prompt limits rely on cooperation.

## Run the reviewers

Announce each task, role, workspace, model and effort just before dispatch. Keep
the selected settings separate from those the host confirms. Check for shared
resources, and stagger starts after a database lock ends a worker. Keep logs,
output and status.

Treat a timeout as an unknown outcome. Check the original worker and workspace
before considering another run.

## Record and reconcile

Only the Supervisor writes the external record, through `scripts/review_state.py`.

1. Store each initial report unchanged. A missing role needs a recorded reason and
   stays uncovered. Before the lock, reopen a role only after its worker has
   settled, and record why.
2. Lock once every role has reported or is explicitly unknown. Dispositions,
   replies, verification and follow-ups come after the lock.
3. Record a follow-up request before sending it. Send only the requested and
   explicitly related findings, with evidence, disposition and reason.
4. Record each reviewer's stance. A dispute reopens its finding as unresolved.
5. Close a request with a linked reply or an explicit unresolved reason. Pending
   requests hold up verification and closure.

Before deciding or reusing results, recheck the identity, scope, mutable hashes and
live integration target. If any changed, mark every finding stale, reset fixes to
open, keep IDs and history, and start a fresh review. If the target cannot be
verified, withhold the decision and say what is missing.

## Report

Merge findings by proven cause. Report accepted, rejected, unresolved and
out-of-scope findings, dissent, actual role coverage, gaps, checks and the exact
target. Silence never implies approval. Recommend next steps and state the
remaining risk.
