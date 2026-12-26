# Graph workflow operations

Read only the section needed for the current operation. The shared approval, dispatch-transparency,
role-skill, independence, and publication rules remain in `SKILL.md`.

## Delivery preflight

Choose a complete acceptance scenario before implementation. State supported task/policy schemas,
helper and review depth, and interruption behavior where they affect that scenario. Record excluded
cases and dependencies explicitly. A partial controller repair is not evidence that a blocked product
task can resume. Keep controller maintenance separate from the product task's findings and scope.

Use the `plan` response's `preflight` projection to check the original objective, scope, acceptance
criteria, exact task/policy digests, per-role capabilities, required checks, human decisions, and
finite budgets together. Role capabilities cover possible assignments; the plan's dispatch conditions
still apply. This projection grants no execution permission. Prepare concrete sensitive actions and
their affected files/effects before requesting missing authorization. Reuse applicable prior approval;
a scope approval does not override an execution denial or mandatory stop.

Budget for context reconstruction, complete review inputs, implementation, targeted checks, required
integration/review gates, and bounded repair. An estimate for the next few reads is not a completion
estimate. Choose an adequate finite allowance before initializing the immutable brief, within the
approved policy. Retain consumed counts when assessing continuation; never start a fresh task to
refund them. Unsupported terminal budget extension remains a blocker, not an implicit permission.

For continuation, use the existing run's `resume` response and retained task reference. Settle unknown
check execution and running attempts first, then follow the reported retry, join, or dispatch action.
Do not repeat unchanged approved design work merely because the session restarted. Reuse evidence
only where its original scope, source, authority, and schema contracts still hold. See
[Daily workflow recovery](daily-workflow.md) for the supported boundary.

## Task brief and design loop

The Supervisor records the objective, user outcome, included and excluded scope, constraints,
acceptance criteria, risk, authority, evidence paths, inspection budget, required checks,
specialists, and human decisions. Inspect the selected worktree and protect unrelated changes.

Each initial design generation, design revision, and delivery redesign opens a Tech Lead branch
under `design_workflow_version: 1`. The branch receives the task brief and one or more digest-bound
`design_evidence` inputs. Read them in ascending page order. Initial design gets the recorded route, tags, and mapper evidence
references. Revisions and redesigns get the sealed source collection, actionable finding details,
evidence references, and consolidation dispositions. Relevant preceding design and implementation
documents remain available by reference. For delegated findings, the inputs include only cited
references from the frozen preliminary evidence registry and the Supervisor's actionable dispositions.
The inputs omit accepted echoes, sibling attempt details, and claim data.
Plans without the marker keep the historical architecture and validation research pair.
Assess its dependencies and resources and seal `research_collection` before dispatching that lead.

The direct Tech Lead can use the same task-requested filesystem and external reads that repository
policy allowed for the Impact Mapper's research work, plus its existing Tech Lead capabilities.
Read access stays within the task and policy scope. A v3 `evidence_scout` allowance uses the Tech
Lead's read ceiling for the recorded workflow version. The Tech Lead inspects a bounded set of repository
files, tests, and official documentation. Cite
evidence beside the architecture and validation choices it supports. Record consequential unresolved
assumptions and access gaps. An approved optional `evidence_scout` can answer a named independent
question within the separate helper allowance.

The linked Jira issue remains authoritative for settled requirements, scope, non-goals, and
acceptance criteria. When no Jira issue applies, the immutable task brief is the normalized
authority. The Tech Lead does not restate, reinterpret, or expand settled requirements. It focuses
on implementation decisions and maps each acceptance criterion by identifier to affected
components, code paths, and tests. It prefers established repository patterns and raises only
material gaps, contradictions, or human decisions.

The Tech Lead produces current behavior, interfaces, data/control flow, failure handling,
compatibility, observability, rollout, rollback, alternatives, and test strategy. It writes only
the approved design artifact. Assign inspection work within the task's approved finite allowance
and the policy ceiling. A Supervisor follow-up cannot change a persisted budget by itself.

When a mistake would harm money, permissions or shared data and the result depends on repeats,
retries, overlapping requests or event order, the Tech Lead runs `formal-verification-tla` once
before returning the design and fixes any violation in the design first. The design records the
actions and rules, bounds and result as evidence for later code checks, or reports "not checked" as
a gap if a tool is unavailable; this adds no agent, gate or ledger check. Repeat the check only when
a fix or revision changes a checked rule or step.

The Architect and required read-only specialists independently return `APPROVE`, `REVISE`, or
`BLOCK`, with stable finding IDs and evidence. A blocking finding must identify the acceptance
criterion, in-scope surface, and concrete impact. The Supervisor returns malformed results for
correction without ingesting them, rejects scope expansion, deduplicates valid findings, and sends
one bounded revision packet. The Tech Lead may return `SCOPE_OBJECTION` with the controlling scope
text, missing causal link, and smallest in-scope alternative. The Supervisor adjudicates it.

Each phase has its own finding dispositions. Design findings use `approve`, `revise`, or `block`.
Delivery findings use `accept`, `repair`, `redesign`, or `block`. Do not block a design for an
existing-code defect that the task can repair. Correct the design only when it is incomplete or
unsafe. Otherwise, report the defect at delivery as `REVISE` with a `repair` finding. Record a
finding with `scope=out_of_scope` as a non-blocking `approve` finding. It does not change the gate
outcome or use a loop budget. An unsafe or unauthorized action that violates the approved authority
stays an in-scope `block`.

The design loop allows at most two revision rounds. After the second unsuccessful revision, block
and return the unresolved decision to the Supervisor or human. A material scope expansion requires
the human-authorized new brief and plan path. Implementation waits for design approval.

## Implementation and delivery review

The Senior Engineer receives the approved brief, design, acceptance criteria, and assigned findings.
It is the sole source/test writer, preserves unrelated changes, applies the mandatory role-skill
preflight from `SKILL.md`, runs focused checks, and reports design deviations before implementing
them. It does not commit, push, open a PR, or remove a worktree.

Check environment isolation, supported schemas, and fixture artifact references before expensive
integration runs. First reproduce the affected behavior with a focused test, then run the required
integration checks on the final candidate. After a repair, rerun affected checks before crediting the
fix; preserve unchanged passing evidence where its source contract permits reuse. Syntax parsing,
design approval, and prose review are separate evidence and cannot substitute for behavioral tests.

For new delivery plans with `simplification_review_version`, follow
[Simplification review](simplification-review.md) before recording the successful implementation
result. The Supervisor dispatches one fresh read-only session using the existing Code Reviewer
profile, then returns a consolidated reduction packet to the same Senior Engineer within its
active attempt. Settle required proposals, retain optional preferences as non-blocking, and bind
the report, dispositions, affected validation, and final checkpoint in the implementation handoff.
The engine binds the assignment; the Supervisor enforces this instruction-level pass. It is not
part of the four-reviewer collection and does not add a ledger branch or repair budget.

At a stable checkpoint, dispatch exactly four fresh Code Reviewers and a Test Engineer in parallel
only when their resources do not conflict. The reviewers receive separate assignments: clean code
with `clean-code-review`, clean architecture with `clean-architecture-review`, naming only, and
bug hunting with the verified assigned skill (`review-bugbot` on Cursor, `review-agent` on Codex,
or the separately installed `bug-hunter-review` on Claude).
All four reviews are mandatory. The bug hunter traces concrete introduced failures and applies
the assigned skill in place, without helpers or nested reviewers. The Supervisor supplies the approved
comparison and Cursor's already-reviewer prompt shape when applicable. Missing required skill content
makes the review incomplete. The naming reviewer checks identifiers and terminology, not
behavior, architecture, security, performance, or test coverage. Add required read-only specialists.
The Test
Engineer independently maps acceptance criteria to evidence and distinguishes regressions from
unrelated failures. Reviewers and testers do not repair their own findings.

The Supervisor deduplicates findings and sends one coherent repair packet to the Senior Engineer.
Return each repair to the independent gate that raised it. Repeat only affected checks unless a new
change, failure, or unresolved risk justifies broader verification. The delivery loop allows at most
three repair rounds. Material interface, dependency, persistence, security, deployment, or scope
changes return to design.

## Concurrency and evidence

Before each graph fan-out, assess data dependencies plus writable paths, mutable state, build output,
databases, ports, devices, and constrained external services. Serialize conflicts or record an
explicit dependency. Keep one writer. Give each node bounded inputs, actions, outputs, inspection
budgets, and a stopping condition.

Start independent reviewers and specialists with fresh context reconstructed from verified task,
design, stable diff/checkpoint, acceptance, and evidence artifacts. Do not pass worker reasoning or
Supervisor narration. Same-role repairs may retain that role's own context. Research nodes return
evidence manifests only and never write, test, decide, create findings, or spawn children.

Verify input byte counts and hashes before reviewer dispatch. Use explicit UTF-8 and plain pipes
for large JSON/text transfers, retrieve every page, and cache the verified complete artifact before
bounded display. A truncated display or missing tool result is an input gap. Restore it before
requesting a verdict. Keep peer reports and agent rosters that expose peer conclusions out of
independent reviewer inputs; preserve completed reviews only when their original independence holds.

Prefer repository evidence with stable file, line, command, log, or artifact references. Keep noisy
exploration in role sessions and return compact packets with exact failures, contradictions,
provenance, uncertainty, and truncation. External, destructive, production, costly, and scope-
expanding effects remain explicit authority boundaries.

## Closure and handoffs

For format 7 repairs, produce, check, inspect the cause, correct within existing authority, then retry
within the remaining allowance. Preserve the failed attempt and return each finding to its originating
gate. Design causes return to Tech Lead/Architect; dependency or infrastructure ambiguity returns to
the Supervisor. Unknown causes require judgment rather than inferred permission. Read the verified
repair/constraint projection supplied with the claim, and retain the full brief by reference.
All mandatory review and assembled integration gates remain required for each repaired generation.
Fresh passing checks cannot refresh a source binding captured for an earlier review collection.

Close only when every acceptance criterion has evidence, the approved design still matches, no
blocking or major finding remains, required checks pass, unrelated failures are separated, and
rollout/rollback/approval conditions are satisfied. Repository delivery also requires exactly one
review-ready PR created or the exact existing PR updated and verified through the publication
contract. A publication blocker means incomplete delivery.

Minimum handoffs:

- task brief: scope, non-goals, constraints, acceptance, risk, authority, evidence and budgets;
- historical research: verified evidence manifest, null decision, and empty findings;
- design/review: proposal or decision, stable findings, evidence, revisions and unresolved choices;
- implementation: changed files, acceptance mapping, checks, deviations, risks and skill usage;
- simplification when planned: reviewed checkpoint, concrete reductions, preservation evidence,
  writer dispositions, resulting checkpoint, lifecycle and separate usage;
- code review/test: independent decision, evidence, gaps, conformance and required skill usage;
- helper: the selected canonical helper packet and registered lifecycle, never a parent decision;
- closure: delivered outcome, validation, residual risk, approvals and next action.

For reviewer-initiated conditional fan-out, the primary reviewer freezes preliminary findings and
submits the exhaustive ID-only request. The Supervisor validates, dispatches, seals, and consolidates
the collection. Never pass raw authority, paths, prompts, operation IDs, or dispatch control data.
New panel plans permit only Security Reviewer children, keeping exactly four Code Reviewers.
Historical plans retain their recorded optional delegation behavior.
