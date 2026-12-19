---
name: review-panel
description: Run an eight-role independent read-only review panel with merged evidence. Use for an explicit panel request or a panel stage delegated by an authorized workflow. Do not use for ordinary solo reviews or as an implementation workflow.
---
# Review panel

For new native assignments, check the live host catalog (`list_agent_models`
on Codex). Choose the newest compatible model for the role, tools and effort.
Honor user pins and required families. Compare versions numerically within
a family. If a preset or inherited default cannot guarantee that choice,
use a configurable agent with the exact ID, effort and original role limits.
On Codex use `fork_turns: "none"` for overrides. If you cannot verify or
honor the selection, report the limitation and follow the workflow's
fallback rules. Never silently downgrade.

Use only for an explicit panel or an authorized workflow's review stage. Review is read-only. It grants no repair, publication, profile changes or extra approval gate. Only a separately authorized verifier may run focused checks in disposable locations.

The Supervisor verifies and reconciles evidence, never votes or repairs. Unless the user narrows scope, assign eight fresh independent reviewers for code quality, architecture, naming, bug hunting, regression, logic, counterexamples and validation audit. Read [role contracts](references/reviewer-contracts.md), [persistence](references/persistence.md) and, before external dispatch, [dispatch](references/opencode-dispatch.md).

Freeze workspace, base, head, review revision, scope, allowed paths, tree status and hashes of mutable evidence. Bind any separate integration target to its live resolved commit as a named input. Share only the same frozen identity, intent and raw evidence with first-pass reviewers. Exclude author arguments, existing findings and preferred outcomes. Set boundaries, focus, stop and report requirements. Prohibit further delegation unless authorized. Prompt limits are cooperative.

Verify exact native or Muse selections against a trusted listing. Honor user pins, never substitute. Announce task, role, workspace, model and effort immediately before dispatch. Distinguish selections from trusted observations. Check shared resources, stagger after terminal database locks, retain logs, output and status. A timeout is unknown. Check the original worker and workspace before considering another execution.

Only the Supervisor writes the external record via scripts/review_state.py. Keep initial reports immutable. A missing role needs a recorded reason and remains uncovered. Reopen before lock only with a reason after settlement. Lock once all roles have reported or are explicitly unknown, before any disposition, reply, verification or follow-up. Record requests before sending only requested and explicitly related findings with evidence, disposition and reason. Record stances. Disputes reopen findings as unresolved. A request needs a linked reply or explicit unresolved reason. Pending requests block verification and closure.

Before decisions or reuse, recheck identity, scope, mutable hashes and live integration resolution. On change, invalidate every finding, reset fixes to open, preserve IDs and history, stop decisions and closure, and start a fresh review. Block if unverifiable.

Merge by proven cause. Report accepted, rejected, unresolved and out-of-scope findings, dissent, actual role coverage, gaps, checks and exact target. Silence never implies approval. Recommend next steps and state residual risk.
