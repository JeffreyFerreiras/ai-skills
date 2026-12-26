---
name: full-send
description: Complete an explicitly requested full-send workflow with code or prose review and authorized delivery. For repository delivery, finish at a verified PR merge. Questions about the skill or quoted names do not invoke it.
---

# Full send

Own the requested work through its authorized endpoint. Start only when the user
intentionally requests full send or invokes `$full-send`. A question, quotation,
or incidental phrase is not an invocation. Explicit limits still apply. If full
stop is also requested, resolve the intended endpoint before any merge.

## Scope and authority

Identify deliverables, audience, acceptance criteria, allowed paths, destination,
and existing work. Inspect repository status before edits, preserve unrelated
changes, and use a dedicated task worktree.

An explicit repository full-send request authorizes scoped commits, task-branch
pushes, PR creation or update, and merge after the gate passes. Rebase and
force-with-lease are limited to that branch, with its expected remote head
verified before rewriting. Never use `git-push` here; it stages all pending work.

The request selects the applicable review stages below and their independent
agents. It does not authorize external messages, thread resolution, production
changes, deletion of user data, profile changes, or unrelated work. Draft replies
unless posting is separately authorized. Honor system and host approvals and
project testing rules. Use authorized test methods directly.

For prose outside repository delivery, return accepted text or write it to the
already authorized destination. Do not create a PR or send or publish the text
elsewhere merely because full send was invoked.

## Select the work and review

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

Resolve needed skills from the host catalog, then a known sibling installation.
Read only those selected for the task. Check availability before the stage that
needs them. A missing required dependency or independent reviewer is a blocker.

- **Code or runtime behavior:** apply relevant implementation guidance, including
  `clean-code` for production code and architecture guidance when boundaries
  change. Run the smallest set of relevant tests, lint, type checks, and builds.
  Outside a graph run, if a mistake in the change would harm money, permissions
  or shared data, the result depends on repeats, retries, overlapping requests
  or event order, and no project check covers it, the implementation writer runs
  `create-formal-verification-skill` once before the panel. Its generated files,
  including the new skill, stay on this code route even under `orchestrator-mode`
  and start neither `writing-loop` nor `generic-loop`. Report older bugs without
  fixing them; if the skill or its tools are missing, report "not checked" and
  continue, but run the check even if charts are unavailable.
  Run `review-panel` once per delivery, as the final review before the merge
  gate: finish the work, bring the branch up to date, and get required CI passing
  first. Give it the scoped diff, untracked task files, and validation evidence.
  Keep all roles defined by the panel unless the user narrows it.
  Reviewers remain read-only;
  only the implementation writer makes repairs.
- **Requested prose writing or editing:** use `writing-loop`. It owns the prose
  reviews and repair budget. Deliver the exact text its Editor and English
  Teacher accept. This includes documentation, instructions,
  PR titles and bodies, and requested written updates, except a skill
  create-or-update governed below. Routine status messages,
  internal role packets, and unchanged quotations do not start loops. Do not
  add another reduction stage or writing reviewer.
- **Mixed work:** apply both routes to their respective deliverables and verify
  prose claims against implemented behavior, except a skill create-or-update
  governed below. A skill instruction is prose with
  an execution contract; validate its resources and test its decisions.
  File extensions alone do not determine the route.

When `software-engineering-graph` is requested or repository-required, it owns the
approved plan, implementation, review and test gates, repair budgets, and
publication through its Pull Request Engineer. Use that approved review route
instead of adding a second delivery engine or changing assignments silently.
Its existing gates do not establish full review-panel coverage. If that panel
is separately required, account for it in the approved plan. Never start
`generic-loop` alongside it for the same edits.

When `orchestrator-mode` governs creating or updating an agent skill, the
existing `generic-loop` is the one owner of that skill edit, never alongside
graph, panel, or `writing-loop` for the same skill edits, using one bound
Writer, a non-Writer verifier, a fresh Reviewer, and one shared repair budget.
If graph is also required and both contracts cannot be met by one approved
route, pause before edits. Full send retains its publication and merge endpoint
outside the graph. Ordinary code or prose, including separately reviewed PR
titles and bodies, keeps the routes above. Never start competing loops.

## Work, prove, and settle findings

Complete the smallest change that meets the request. Gather evidence appropriate
to the behavior through reproduction, focused checks, or UI/runtime inspection.
Add a regression test when it proves relevant behavior that lacks coverage.
Separate unrelated failures from failures caused by this change.

Outside the graph, keep one implementation writer and at most three code repair
attempts by default; the initial implementation is not a repair. Consolidate
panel and CI findings with evidence, dispositions, and stable issue identities.
Fix in-scope defects and explain rejected or out-of-scope findings. Never rerun
the panel, or part of it, unless the user asks. Check each repair made after it
with focused tests, required CI, and your own read of the diff since the panel's
head, and report that those commits had no panel review. If a repair changes the
design or scope, stop and ask the user. The writing loop retains its own
three-repair limit. A skill create-or-update governed above returns all fixes
and final evidence to the loop's original Writer and shared budget. Retries, rebases,
and new CI feedback do not reset any budget.
Stop early when the applicable reviews pass.

Retain scope, current candidate or head, proof, findings, consumed repairs,
workflow owner, endpoint, and active monitor in task state. Changed inputs
invalidate affected proof. They do not reopen the panel: the single-panel rule
takes precedence over `review-panel`'s instruction to start a fresh review when
its target changes. A governed skill edit after acceptance needs a new
`generic-loop` version and review; any other prose edit after acceptance needs a
new writing-loop version and review. Material scope or design changes return to
the governing plan or the user.

## Deliver or report a blocker

For repository delivery, read [Repository delivery](references/repository-delivery.md)
before publication or monitoring. It defines PR preparation, the live merge gate,
and verified completion.

For prose-only delivery, require current governing-loop acceptance and evidence
for factual and contractual claims: a governed skill edit requires current
`generic-loop` acceptance, while ordinary prose and PR titles and bodies require
current writing-loop acceptance. Return the accepted artifact in the requested
format. Do not require Git or CI when irrelevant.

Continue authorized work and monitoring within its stated budget. Do not assume
ending the turn schedules a wakeup. When evidence is missing or a gate fails, first
try to obtain the evidence or fix the cause within the repair budget. Stop when
repairs are exhausted, the gate cannot be fixed, or an ambiguity would change the
result. Complete independent authorized work,
preserve the candidate, and report the exact remaining issue. When user input is
required, use the host's question tool with the blocker, options, and recommendation.
No answer supplies no additional permission.

Report the artifact or verified PR URL, final version or head, checks actually
run, review outcome, material decisions, and blockers. For a merged PR, include
the merge commit. Never call stale, incomplete, or unknown results approved.

## Source

Adapted from [Theo Browne's full-send](https://github.com/t3dotgg/tstack/blob/1085050f3baed1ac724caa4a8166145fb2ac88af/skills/full-send/SKILL.md),
pinned at `1085050f3baed1ac724caa4a8166145fb2ac88af`.
Local routing and authorization replace the upstream dependencies and blanket
testing overrides. License: [MIT](LICENSE.txt).
