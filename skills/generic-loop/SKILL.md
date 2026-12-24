---
name: generic-loop
description: Run bounded Plan, Write, Validate, and independent Review repair cycles with one Writer and a fresh Reviewer each pass. Use when the user asks for a loop, write-then-review cycle, or bounded repair loop. Ordinary single-pass edits do not require this protocol. Use software-engineering-graph for broader multi-role orchestration.
---

# Generic loop

Coordinate Plan → Write → Validate → Review for a bounded change.

## Assign the roles

- The Supervisor alone coordinates and updates state.
- One Writer makes every edit for the entire task.
- A verifier who is not the Writer runs the checks.
- A fresh independent Reviewer examines each pass.

Workers cannot delegate. Use the strongest confinement the host offers, check
that edits stay in scope, and disclose any remaining risk. Missing confinement is
a risk to report, not a reason to refuse the work. Prompt instructions alone
cannot enforce isolation.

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

## Freeze the plan

Resolve model and effort assignments first, then freeze a task ID, request, scope,
exclusions, acceptance IDs, ordered checks, exact assignments and a baseline
snapshot. Keep frozen assignments on resume.

The Supervisor may be the Writer only when no Writer can be dispatched, and that
choice is made during planning. A material change to the plan needs a new task.
An equivalent retry keeps every repair already spent.

## Save state

Keep complete, sequenced checkpoints outside the candidate, with an integrity
check and a prior good copy. Each one holds the plan, identities, current
snapshot, repair reservations, worker intents, results by round, findings and
decisions. Save at each transition, including before and after dispatch and after
each check. Publish checkpoints atomically where the host supports it.

## Dispatch

Before dispatch, save the attempt ID, idempotency key, exact assignment and target
digest. Confirm that the host supports the assignment, then announce its name,
scope, model and effort. Afterwards record the handle, outcome and, separately, the
actual assignment when trusted metadata shows it.

After an interruption, load the latest valid checkpoint and compare every prepared,
unknown or running attempt with the host. Before any new dispatch, prove that the
old worker ended and can no longer write. Repeat the same intent only when it is
proven idempotent.

## Bind the evidence

Tie evidence to a SHA-256 manifest of the workspace, base, scope, exclusions and
every scoped path. Include metadata, actual bytes, untracked entries, deletions and
renames. Recompute it on resume, after edits and checks, and before accepting a
review. A changed candidate invalidates its approvals, checks and finding
resolutions, but finding IDs and spent reservations remain.

## Validate and review

1. After the Writer finishes, verify the live snapshot.
2. Have the verifier run the frozen checks in order. A failed check holds back this
   pass's review and approval. Return it to the Writer as a repair.
3. Give a fresh read-only Reviewer the snapshot, diff, plan, identities, check
   results and finding ledger.
4. Require one decision, with evidence linking every finding to an acceptance ID.
   Require an explicit resolution of each earlier finding against the current
   snapshot. A finding the Reviewer omits stays open.

Approve only with complete current evidence and an unchanged candidate. For a
revision, reserve a repair before returning the findings to the same Writer. Allow
three repairs after the initial write. A crash consumes its reservation.

## When to stop

Try to resolve uncertainty from checkpoints, the host and the workspace first.
Block the loop only when one of these remains:

- State, a worker's outcome or the Writer's identity is still uncertain.
- Part of the scope is unreadable, or something changed outside it or unexpectedly.
- A required result is missing or untrusted.
- The repairs are exhausted, or a safety condition is unresolved.

Finish independent authorized work, then report the blocking evidence and the last
trusted snapshot.
