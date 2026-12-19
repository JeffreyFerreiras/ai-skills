---
name: generic-loop
description: Run bounded Plan, Write, Validate, and independent Review repair cycles with one Writer and a fresh Reviewer each pass. Use when the user asks for a loop, write-then-review cycle, or bounded repair loop. Ordinary single-pass edits do not require this protocol. Use software-engineering-graph for broader multi-role orchestration.
---

# Generic loop

Resolve assignments before freezing the plan. Keep frozen assignments on resume.
For new native assignments, check the live host catalog (`list_agent_models`
on Codex). Choose the newest compatible model for the role, tools and effort.
Honor user pins and required families. Compare versions numerically within
a family. If a preset or inherited default cannot guarantee that choice,
use a configurable agent with the exact ID, effort and original role limits.
On Codex use `fork_turns: "none"` for overrides. If you cannot verify or
honor the selection, report the limitation and follow the workflow's
fallback rules. Never silently downgrade.

Coordinate Plan → Write → Validate → Review for a bounded change. Keep one Writer for the entire task, a non-Writer verifier and a fresh independent Reviewer each pass. The Supervisor alone coordinates and updates state. Workers cannot delegate. Use the strongest available confinement, verify scope and disclose residual risk. Prompt instructions alone cannot enforce isolation.

Freeze a task ID, request, scope, exclusions, acceptance IDs, ordered checks, exact model and effort assignments and baseline snapshot. Bind the Supervisor as Writer only at planning time if no Writer can be dispatched. Material changes require a new task. Equivalent retries retain all spent repairs.

Keep complete, integrity-checked, sequenced checkpoints outside the candidate with a prior good copy. Preserve the plan, identities, current snapshot, reservations, worker intents, per-round results, findings and decisions. Save at each transition, including before and after dispatch and after each check. Use atomic publication where available. Block ambiguous state.

Before dispatch, persist the attempt ID, idempotency key, exact assignment and target digest. Verify host support and announce the name, scope, selected model and effort. Record the handle, outcome and trusted actual assignment separately. On interruption load the latest valid checkpoint, reconcile prepared, unknown or running attempts with the host and prove termination and loss of write access before any new dispatch. Retry the same intent only with proven idempotency. Block uncertain execution or lost Writer identity.

Bind evidence to a SHA-256 manifest of workspace, base, scope, exclusions and all scoped paths including metadata, actual bytes, untracked entries, deletions and renames. Recompute on resume, after edits and checks, and before accepting review. A changed candidate invalidates all approvals, checks and finding resolutions. Preserve finding IDs and spent reservations. Block unreadable scope, scope escape or unexpected mutation.

After the Writer settles, verify the live snapshot. Have the verifier run frozen checks in order. Block failure or drift. Give a fresh read-only Reviewer the snapshot, diff, plan, identities, check results and finding ledger. Require a single decision and evidence linking every finding to an acceptance ID. Omitted findings remain open. Require explicit current-snapshot resolution of each prior ID.

Approve only on complete current evidence and an unchanged candidate. For a revision reserve a slot before dispatching the same Writer. Allow three repairs after the initial write. Crashes consume reservations. Block on exhaustion, untrusted or missing results, or unresolved safety conditions. Report the blocking evidence and last trusted snapshot.
