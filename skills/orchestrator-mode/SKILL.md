---
name: orchestrator-mode
description: Orchestrate with the primary only thinking and dispatching little helpers through OpenCode or authorized native Codex using a selectable model. Use when the user asks for orchestrated delegation or requires the primary to delegate all reads, writes, and checks. Do not use for direct implementation or single-agent work.
---

# Orchestrator Mode

The primary thinks and orchestrates. Little helpers handle the task's file reads, research, edits, and validation through OpenCode or authorized native Codex.

Invoke as `$orchestrator-mode <task>` to match each helper to the job's difficulty and prefer suitable free routes, or `$orchestrator-mode model=<provider/model> <task>` to pin the model for every helper and follow-up. The choice applies to helpers only. Verify the full ID in the runtime catalog. If the pinned model is unavailable or ambiguous, report the blocker and ask for a replacement. Resolve conflicts with fixed-role plans before dispatch.

## Primary boundary

The primary may plan, compose job packets, dispatch and monitor workers, accept evidence, and communicate. For dispatch preflight, the primary may load `$little-helper` and inspect CLI help, model metadata, and provider terms. Delegate task instructions, file and Git inspection, task research, edits, and validation to helpers. Keep implementation authority separate from design-only work.

## Job packets

Give each little helper job a self-contained packet with a one-sentence objective, 1 to 5 exact ordered steps, owned paths and allowed actions, the expected output with acceptance criteria, one focused verification, and stop conditions. Record the start time immediately before first dispatch and give the job an absolute deadline 150 seconds later, including dispatch and retry overhead. This Orchestrator Mode limit overrides Little Helper's standalone 120-second limit. Split longer workflows into bounded jobs. For automatic routing, record the difficulty, capability floor, evidence, chosen route and effort, and why they fit.

## Dispatch

Use `$little-helper` for runtime, provider and data checks, effort floors, dispatch, and safe fallback. The policy below sets route order and availability fallback for orchestration only. Apply these choices only to roles without a fixed assignment. Honor a supported user-selected effort independently of the model choice and assess automatic candidates at that effort.

1. Set the capability floor for each bounded job before considering price. Use the [benchmark catalog](references/model-catalog.md) to classify the job as basic, involved, or difficult. Consider ambiguity, dependent reasoning, and how hard an error would be to detect. Specify the required tools, context, modalities, domain evidence, and fit within the deadline. Narrow oversized jobs first.
2. Verify that each candidate's exact route and supported effort meet the floor and Little Helper's requirements. Use the catalog and relevant benchmark results for the kind of work. For specialized work, set the required domain evidence before ranking routes. Use a versioned task benchmark or independently checked results from comparable jobs when the general score is missing or insufficient. An unverified alias or effort is a research lead. Refresh the relevant entries when drift or missing evidence could change the decision. When no user choice or route default applies, prefer the lowest supported effort that meets the floor and job requirements unless the job's reasoning demands or evidence about the deadline favor another eligible effort. Give task-specific evidence priority over differences in composite scores.
3. For a difficult job whose main requirement is deep reasoning, skip the free pool and start with M4 in step 4. For other jobs, try the approved free OpenCode pool first. Its standing approvals are Little Helper's exact routes `opencode/deepseek-v4.1-flash-free`, `opencode/glm-5.3-flash-free`, `opencode/minimax-m3.1-flash-free`, and `opencode/inkling-2-small-free`. Add other exact free routes only when the user has authorized them, and honor any user restrictions. Little Helper's general permission for other verified free models does not apply here. Verify zero input, output, and applicable cache charges. Prefer stronger job evidence and deadline fit. Exclude OpenAI models from both automatic OpenCode pools.
4. When the free pool is bypassed or exhausted, select the first eligible included Go route for the job. Default to `max` on these three routes unless the user specifies a supported effort. Apply steps 1 and 2, including the deadline, and the retry rules below. Start at the relevant tier and consider later tiers in order.

   - Use `opencode-go/muse-ember-1.1` for everyday implementation, scoped research and validation.
   - Use `opencode-go/deepseek-v4.1-flash` for complex implementation and independent review. For independent reviews, use a fresh non-author session under the applicable review workflow. Use Little Helper only for runtime checks and dispatch mechanics. Preserve fixed reviewer assignments.
   - Use `opencode-go/minimax-m4` for difficult reasoning and escalation. If M4 cannot meet the job requirements, continue to step 5.

   Skip the entire Go pool on a confirmed shared limit. Add other exact Go routes only when the user has authorized them. Before dispatch, verify with current read-only evidence that the route uses the included allowance and stops at the provider limit. Extra Usage can charge Console credits. Skip Go when included-only execution cannot be verified, and leave account settings unchanged. Use the provider allowance without a separate quota or spend cap. Paid Go models can consume allowance at different rates and share the included 5-hour, weekly, and monthly limits. Run included Go jobs serially across the orchestration. Reassess the tier for each job and wait for the prior execution to settle before dispatching again. [OpenCode Go limits and Extra Usage](https://opencode.ai/docs/console/go/#usage-beyond-limits)
5. When Go reports a shared limit or no OpenCode route remains eligible, use the authorized native Sol or Astra route through ChatGPT Pro. Verify that the native host will use the Pro session and can dispatch the exact model ID at the selected effort. Apply the same capability and job-fit checks, Little Helper's native effort floor, and its native dispatch instructions. If no authorized native Sol or Astra route qualifies, report the gap and pause the job.

For an authorized native recommendation, prefer the latest available Sol at `high` when it
meets the job's capability floor. Propose the latest available Astra at `xhigh` when a bounded
design or diagnosis needs deeper reasoning and the evidence favors it. For automatic
native routing, verify the Pro session and its included-usage eligibility before dispatch.

Resolve each family independently from the live host listing at the requested effort.
A supported explicit native pin selects that exact model for
all helpers and follow-ups. Verify the model and effort, and confirm that the selected
session and billing terms match the user's authorization before dispatch.

Record the eligible approved pools and share confirmed availability failures and their scope with other jobs in the orchestration. For a confirmed model-specific failure, skip just that model until a confirmed reset or return to service and try the next eligible approved route in order. For a confirmed shared Go limit, mark the included Go pool unavailable until a confirmed reset and stop attempts against that pool. If a confirmed availability failure in the included Go pool leaves its scope unclear, use read-only evidence to resolve the scope before another attempt in that pool. While the scope stays unclear, the included Go pool is ineligible for retry and the native route is eligible only under the same retry and safety checks below.

Retry on a confirmed availability failure only after confirming the prior execution ended without partial workspace or external effects. After M4 fails availability for difficult reasoning, retry only on eligible native Sol or Astra routes. Pause when none remains. Attempt each eligible route at most once for the job, sequentially, within the same original absolute deadline. Start a fresh session or native agent for each retry and update the packet's routing details. Apply Little Helper's stop conditions for all other failures.

An exact orchestrator pin overrides automatic model defaults and disables substitution. Apply the Go exclusions in the benchmark catalog to all dispatches, including pins. Verify the pinned model's availability, data terms, runtime, and billing. Report conflicts with runtime, billing, or fixed-role requirements before dispatch. For a pinned model with no default effort or Little Helper effort floor, prefer `xhigh` when supported unless the user selects another effort.

Run the worker from the intended workspace using Little Helper's dispatch instructions for the selected runtime. Prefer an isolated Git worktree when authorized or repository-required. Before every dispatch announce the worker name, bounded scope, exact model, and actual effort and speed availability.

## Herdr Core on Windows x64

On invocation from local Windows x64 Codex Desktop, before the first dispatch,
run [start-desktop-herdr.ps1](scripts/start-desktop-herdr.ps1) in PowerShell 7
as dispatch preflight. This path requires `CODEX_INTERNAL_ORIGINATOR_OVERRIDE`
equal to `Codex Desktop`, a current `CODEX_THREAD_ID`, and no `HC_TERMINAL_ID`.
It starts or reuses an isolated core for this chat. Keep this chat as the lead.
Record the returned binding. For eligible local CLI workers, follow the
[Desktop workflow](references/desktop-herdr.md) and launch each job with
[desktop-job.ps1](scripts/desktop-job.ps1). Its bounded supervisor automatically
queues completion and blocker notices to this chat, including while idle.
On a matching notice, use `-Receive` to verify and relay the result or question
here. Never redispatch a notice. Keep native subagents on native delivery.
If preflight fails, report it and use normal foreground dispatch.

For a live command center, launch Codex from the target workspace with
[start-orchestrator.ps1](scripts/start-orchestrator.ps1) in PowerShell 7.
Invoke this skill in the attached CLI. Use the [Herdr instructions](references/herdr.md) for managed
terminals, worker replies and delivery checks. For a dedicated local Codex
lead, queue concurrent reports through [send-reply.ps1](scripts/send-reply.ps1).
For each known `RESULT <id> <report>`, respond with exactly `ACK <id>` on
its own, including on retries. Process each ID once. Herdr changes transport only.
Keep the same model, permission, billing, deadline and cleanup rules. Use the
normal dispatch path when the chosen runtime cannot run inside Herdr.

## Supervise

For each running little job, monitor only that job and its deadline. On timeout interrupt the exact process or native agent, mark the job abandoned and unknown, and wait for a confirmed terminal state. Inspect partial effects through a separate bounded helper. Never duplicate an unknown execution or leave background work detached.

## Authority and gates

Preserve authorization, unrelated edits, and existing scope. No installs or syncs, paid activation, commit, push, PR, deploy or production changes, or external messages unless the corresponding user intent exists. If a required graph or generic-loop skill applies, have a helper read and report its actual preflight and approval rules and missing capabilities; never bypass gates, simulate approvals, or change the framework. For new or updated skills require the generic-loop with one immutable Writer, a fresh non-author Reviewer each pass, frozen focused validations, max 3 repairs, and an exact APPROVE, REVISE, or BLOCK decision. Capture artifacts in the repo-conventional location with handoff evidence; do not install or sync the skill automatically. Report unavailable model or effort enforcement as a limitation; ask for the required choice when a workflow actually blocks instead of silently bypassing.
