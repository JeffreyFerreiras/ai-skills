---
name: software-engineering-graph
description: Orchestrate software delivery with approved role/model plans, bounded loops, and independent review and testing. Use for requested graph engineering, multi-agent delivery, or repository-mandated orchestration.
---

# Software Engineering Graph

Inspection or maintenance alone does not start a graph run. For a run, follow
[Rust setup](references/rust-setup.md). Run `python <skill>/scripts/native.py` once
and invoke the printed absolute paths for `graphctl` and `helper-register` directly.
Rebuild on resume or changed or uncertain inputs. Stop on failure.

The Supervisor alone operates the local Rust ledger and dispatches graph nodes.
Use [ledger-operations](references/ledger-operations.md)
for the current operation, [workflow-operations](references/workflow-operations.md) for gate procedures,
and [model-catalogs](references/model-catalogs.md) for verified host assignments. The ledger records
decisions and evidence. The host enforces assignments and actually runs agents.

## Scope and preflight

Read the delivery preflight in [workflow-operations](references/workflow-operations.md) before freezing
a plan. Use [behavioral-evaluations](references/behavioral-evaluations.md) for prompting or catalog changes.
Keep the product outcome in scope. Surface controller failures without assuming
authority to fix them. Before scoping, checkpoint available primary usage, consult
runtime lessons, and use graphctl policy for the selected runtime home. Keep
schema-3 control files out of the consumer repository and installed skill.
Inspect instructions, status, worktrees and base. For new implementation create
one isolated standard Git worktree unless the user selects an existing checkout.
Preserve unrelated changes. Respect policy and report any concrete blocker.

Size cost independently of route. For v2+ bounded low-risk, low-uncertainty
work without mandatory tags is small. Cross-file scope, medium risk or uncertainty,
or non-security mandatory tags require at least medium. High risk or uncertainty,
critical risk, broad changes and security/privacy require large.

Every route starts with the Impact Mapper after explicit human plan approval.
Apply stricter repository requirements. Use advisory for read-only work and
design_only for design. Reserve fast_path for mechanical or documentation work
without production, dependency, data, security, operations or user impact.
Critical delivery requires full_delivery and the security_privacy tag. For delivery_only require a v2+ brief with
authoritative complete requirements, acceptance criteria, resolved design and
implementation decisions, no open items, low/medium risk and uncertainty,
bounded or cross-file scope and no security/privacy impact. Otherwise use
full_delivery. Escalate when evidence contradicts readiness.

Preview with graphctl plan. Present sequence, route, size, relevant and omitted
roles, alternatives, verified host and exact model and effort for all possible
assignments including conditional ones, and the bounded helper allowance.
Resolve each family to the newest supported version for the chosen effort.
Honor exact pins. New Claude plans instead assign the family names `opus` and
`sonnet`; report a pin to an exact Claude version or Fable as unsupported. Never launch retired GPT-5.6 variants or silently substitute.
Follow [economy-helpers](references/economy-helpers.md) for helpers. Before approving or
dispatching any external route, including a historical assignment, apply the
[OpenCode checks](references/opencode-dispatch.md) for live model and effort, data use,
training, retention, region, authorization and included usage without overages.
Report unverified Supervisor settings as advisory.

Refresh the preview after changes. Initialize only the final brief, then approve
its exact digest with human authorization. Initialization freezes the brief
even while approval is pending. Material changes to scope, route, authority or
assignments require a new plan, run and approval. Preserve evidence and budgets.
Use existing approval for unchanged retries and routine in-scope work.

## Execution

<!-- dispatch-transparency:start -->
Immediately before every dispatch, tell the user the concrete agent or task name, the bounded scope,
the exact approved model, and the exact approved reasoning effort. This applies to every initial dispatch,
fan-out member, retry, replacement, follow-up, and same-role continuation. Refuse the dispatch when
the concrete identity or any approved assignment value is unavailable, unverifiable, or mismatched;
do not infer, substitute, or silently inherit missing values. When dispatching several agents together,
use one compact announcement that lists every concrete name and identifies which work will run in parallel.
<!-- dispatch-transparency:end -->

Serialize conflicting work. Verify resources and writable paths before
parallel work. Give workers only claimed envelopes.
Keep control metadata private. Research is evidence-only. Restrict helper
dispatch to approved parents and allowances. No nested helpers.
Use `resume` after interruption. Settle running attempts
from actual evidence or fenced timeouts before new dispatch. Never reset budgets.
Resolve out-of-scope findings without consuming repair rounds. Preserve required
independent gates and stop on terminal denials.

For design, the Tech Lead authors and the Architect and required specialists
independently decide. Limit revisions to two. Only the Senior Engineer writes
source and tests. Require clean-code and clean-architecture-code with evidence.
Before recording each successful new-plan implementation, run a fresh read-only
simplification review per [simplification-review](references/simplification-review.md). Only the writer
applies accepted reductions. Preserve historical approved workflows.

At a stable checkpoint obtain four independent fresh reviews covering clean
code, architecture, naming and bug hunting, plus an independent Test Engineer
and required specialists. Verify assigned skill use and reports. Missing required
skills block success. Verify the exact skill sources during preflight.
Require full reads before work, including repairs. Assign clean-code-review and
clean-architecture-review separately. Naming stays naming-only. Bug hunting uses
review-agent on Codex, review-bugbot on Cursor and bug-hunter-review on Claude.
Bug hunting and simplification run in place without delegation.
Return consolidated repairs to the writer and affected gates.
Limit delivery to three repair rounds. Return redesign to design gates.

## Publication and closure

Read [publication](references/publication.md) during planning and again before publication or
cleanup. Include a dedicated Pull Request Engineer, exact repository, remote,
base, head, allowed non-force actions and generated paths in the delivery plan.
Only this fresh agent commits, pushes, manages the PR and cleans up. Publish
after gates using initial plan approval. Update the matching PR or create one.
Verify exactly one review-ready PR at the reviewed head and target. If publication
or verification fails, report delivery as incomplete. Cleanup needs separate
destructive authority and a clean checkout.

Close only when acceptance and design evidence match, required checks pass,
blocking and major findings are resolved, and rollout and rollback conditions
hold. Report observed token usage and coverage or mark them unavailable.
