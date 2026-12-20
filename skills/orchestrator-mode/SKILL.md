---
name: orchestrator-mode
description: Orchestrate with the primary only thinking and dispatching little helpers through OpenCode or authorized native Codex using a selectable model. Use when the user asks for orchestrated delegation or requires the primary to delegate all reads, writes, and checks. Do not use for direct implementation or single-agent work.
---

# Orchestrator Mode

The primary thinks and orchestrates. Little helpers handle the task's file reads, research, edits, and validation through OpenCode or authorized native Codex.

Invoke as `$orchestrator-mode <task>` to select a model by task and prefer its eligible free route, or `$orchestrator-mode model=<provider/model> <task>` to pin the model for every helper and follow-up. The choice applies to helpers only. Verify the full ID in the runtime catalog. If the pinned model is unavailable or ambiguous, report the blocker and ask for a replacement. Resolve conflicts with fixed-role plans before dispatch.

## Primary boundary

The primary may plan, compose job packets, dispatch and monitor workers, accept evidence, and communicate. For dispatch preflight, the primary may load `$little-helper` and inspect CLI help, model metadata, and provider terms. Delegate task instructions, file and Git inspection, task research, edits, and validation to helpers. Keep implementation authority separate from design-only work.

## Job packets

Give each helper a one-sentence objective, 1 to 5 ordered steps, owned paths and allowed actions, a deliverable, acceptance criteria, a focused check and stop conditions. Record the task class, difficulty, capability floor, evidence, route and effort. Split oversized jobs before dispatch.

Set one absolute deadline immediately before the first dispatch of each packet. Allow 150 seconds for Routine, 180 for Complex and 480 for Difficult, including startup and availability retries. These limits override Little Helper's standalone defaults. Honor any tighter user or workflow deadline. Never extend a running packet or restart the clock for an availability retry.

## Dispatch

Use `$little-helper` for runtime, provider and data checks, effort floors, dispatch, and safe fallback. The policy below sets route order and availability fallback for orchestration only. Apply these choices only to roles without a fixed assignment. Honor a supported user-selected effort independently of the model choice and assess automatic candidates at that effort.

1. Set the capability floor for each bounded job before considering price. Use the [benchmark catalog](references/model-catalog.md) to classify the job as basic, involved, or difficult. Consider ambiguity, dependent reasoning, and how hard an error would be to detect. Specify the required tools, context, modalities, domain evidence, and fit within the deadline. Narrow oversized jobs first.
2. Verify that each candidate's exact route and supported effort meet the floor and Little Helper's requirements. Use the catalog and relevant benchmark results for the kind of work. For specialized work, set the required domain evidence before ranking routes. Use a versioned task benchmark or independently checked results from comparable jobs when the general score is missing or insufficient. An unverified alias or effort is a research lead. Refresh the relevant entries when drift or missing evidence could change the decision. When no user choice or route default applies, prefer the lowest supported effort that meets the floor and job requirements unless the job's reasoning demands or evidence about the deadline favor another eligible effort. Give task-specific evidence priority over differences in composite scores.
3. Select the most demanding applicable task, even when a cheaper model clears the numerical floor. Read the table from Muse toward Astra. Use the first eligible route at or above the selected model. Try that model's eligible free route before its Go equivalent. Switching providers for the same model addresses availability only.

   | Class | Work | First choice | If unavailable |
   | --- | --- | --- | --- |
   | Routine | Discovery, mechanical edits, routine implementation, tests and scoped research | `opencode/muse-ember-1.1-free` | `opencode-go/muse-ember-1.1` |
   | Complex | Complex implementation or independent review | `opencode/deepseek-v4.1-flash-free` | `opencode-go/deepseek-v4.1-flash` |
   | Difficult | Subtle bugs, competing diagnoses or difficult reasoning | `opencode-go/minimax-m4` at `max` | Sol |
   | Difficult | Architecture or cross-component reasoning | Latest compatible native Sol at `high` | Astra |
   | Difficult | Critical decisions or two failed acceptance checks on successive submissions | Latest compatible native Astra at `xhigh` | Pause |

   For independent reviews, follow the review workflow and use a fresh non-author session on every route. Use Little Helper only for runtime checks and dispatch mechanics. A reviewer finding a defect is a successful review if it meets the brief.

4. Check region and privacy requirements for every route. For free candidates, verify [current terms](references/model-catalog.md#free-routes) and zero input, output and applicable cache charges. Skip both free routes on a confirmed shared free limit. Skip every route whose data terms conflict with the task, including paid equivalents. Default to at least `high` for free models and `max` for complex work, independent reviews or when only that effort has sufficient evidence. Default the three listed Go routes to `max`. Other OpenCode routes require explicit user selection. Exclude OpenAI models from automatic OpenCode routing.

   Use Go only with current read-only evidence that usage comes from the included allowance and stops at the limit. Skip Go if coverage is uncertain or a shared limit is confirmed. Leave account settings unchanged. Models consume the shared 5-hour, weekly and monthly allowances at different rates. Run Go jobs serially and wait for the previous execution to settle. [Go limits and Extra Usage](https://opencode.ai/docs/console/go/#usage-beyond-limits)

5. For native assignments, verify authorization, ChatGPT Pro session, included usage, exact host model, effort and job fit. Use Little Helper's native dispatch instructions. If no eligible route remains, report the gap and pause. Never substitute a weaker model.

Resolve each family independently from the live host listing at the requested effort.
A supported explicit native pin selects that exact model for
all helpers and follow-ups. Verify the model and effort, and confirm that the selected
session and billing terms match the user's authorization before dispatch.

Record the eligible approved pools and share confirmed availability failures and their scope with other jobs in the orchestration. For a confirmed model-specific failure, skip just that model until a confirmed reset or return to service and try the next eligible approved route in order. For a confirmed shared Go limit, mark the included Go pool unavailable until a confirmed reset and stop attempts against that pool. If a confirmed availability failure in the included Go pool leaves its scope unclear, use read-only evidence to resolve the scope before another attempt in that pool. While the scope stays unclear, the included Go pool is ineligible for retry and the native route is eligible only under the same retry and safety checks below.

## Availability and acceptance

Retry an availability failure only after confirming the cause, terminal exit and absence of partial workspace or external effects. Try each eligible route at most once per packet, sequentially, in a fresh session within the original deadline. Retain the original class, update the route details and recheck eligibility. Do not retry timeouts, uncertain state, permission errors or unsafe effects.

Verify timely terminal completion, exit status, events and the actual result against the original criteria. For a reproducible, in-scope failure attributable to that work, have a separate bounded helper inspect the diff or read-only deliverable and establish a safe handoff before assigning a correction. Preserve useful changes. Send the failing evidence, allowed paths, current state and unchanged acceptance check to a fresh worker. Keep one failure count for the deliverable across sessions, availability retries and revisions.

- After the first rejected submission, advance from the actual model to the next eligible family in the table. Skip the same model's other provider. Use at least the new family's class and preserve any higher task requirement.
- After the second rejection, go directly to Astra. Default to `xhigh` unless the user selected another supported effort. Stop after any Astra rejection, when no stronger eligible model remains or when the repair budget is exhausted.
- Allow at most two correction packets, each with its own class deadline inside the original task's outer deadline and repair budget. Count one rejection per submission, regardless of the number of failing assertions. Record total elapsed time from initial dispatch, corrections and final verification. Never count availability failures as rejections.

Honor fixed roles, explicit pins, independent reviews and any workflow's original-writer or approval rules. Where reassignment is prohibited, return evidence to the designated owner. Do not escalate on a changed brief, broken fixture, unrelated failure or unverified result. Stop and report the blocker when safe continuation is uncertain.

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
