---
name: little-helper
description: Delegate one tiny, precisely specified job through OpenCode. Prefer verified free models before the authorized paid fallback. Honor explicit model, provider, and effort choices, including Muse workers. Use for narrow helper tasks, not general implementation, open-ended research, or independent review.
---

# Little Helper

Delegate one precisely scoped, safely interruptible job. The parent plans and verifies it. Never dispatch merely because this skill is being edited. Exclude independent review and Laya. Narrow broad work before increasing model capability.

## Select

Use a separate OpenCode session unless the user explicitly requests native Codex or an exclusively native model. Check the intended workspace's CLI version, model listing and detailed metadata, availability, tools, limits, effort syntax, prices, regions and data terms for everything the worker could access. Verify missing evidence with the provider. Never change global settings or credentials. Reject every GPT-5.6 variant.

Honor explicit model, runtime, provider and effort choices independently, including user exceptions to effort floors. Require supported variants. Never silently substitute for an exact-only request. For Muse Spark without an exact ID, prefer opencode-go/muse-spark-1.3-contributor then another eligible listed Spark. Report blockers.

Prefer opencode/deepseek-v4.1-flash-free, then another suitable verified free model. Verify zero input, output and applicable cache token prices. Consider GLM Flash for bounded coding and MiniMax Flash for larger context. Inkling retains requests and may train on them. Default free effort floor is high. Use max for difficult reasoning, ambiguity or subtle errors when supported.

When no eligible free option remains, explain the authorized Go fallback. For everyday implementation, scoped research and validation, prefer `opencode-go/muse-ember-1.1`. For complex implementation steps, start with `opencode-go/deepseek-v4.1-flash`. Reserve `opencode-go/minimax-m4` for difficult reasoning and escalation. Start at the job's tier and consider later tiers only if eligible and time permits. Default these three routes to `max` unless the user specifies another supported effort. Skip the entire Go pool on shared limits. Other paid routes require user selection. Muse Spark defaults to at least xhigh. Native Codex defaults to at least high. Never infer capability or speed from labels alone.

## Execute

For new native assignments, check the live host catalog (`list_agent_models`
on Codex). Choose the newest compatible model for the role, tools and effort.
Honor user pins and required families. Compare versions numerically within
a family. If a preset or inherited default cannot guarantee that choice,
use a configurable agent with the exact ID, effort and original role limits.
On Codex use `fork_turns: "none"` for overrides. If you cannot verify or
honor the selection, report the limitation and follow the workflow's
fallback rules. Never silently downgrade.

Record a scoped baseline. Send only the objective, one to five steps, workspace, permitted paths and actions, exclusions, deliverable, focused acceptance check, model and effort rationale, price evidence, start, absolute deadline, stop conditions and report format. Preserve others' edits. Forbid subdelegation, extra research, scope expansion, background work, unrequested retries, commits, pushes and publishing.

Use a fresh private session. Run opencode run in the intended workspace with --model provider/model#variant on v2, or verified --variant syntax on older versions. Use --agent build unless specified, --auto unless manual approval was requested, and --format json. Pass the packet as data. Native launches use spawn_agent with fork_turns none. Reuse only a trusted terminal idle session for related work with matching runtime, model, effort and compatible scope. Recheck free pricing and supply a new packet. Use the exact session ID or native followup_task. Never reuse abandoned or uncertain work.

Allow 120 seconds total from first dispatch, including retries. Monitor only progress and real clock time. Bound process trees and waits by remaining time, interrupting early when necessary. At expiry mark ABANDONED_TIMEOUT, stop the identified process tree or native agent and verify termination. Report possible effects and unknown state. Reject late results.

Only a confirmed availability failure permits one automatic retry after exit and absence of effects are verified. Skip failed routes until confirmed recovery, respecting failure scope. Use the same job, fresh session, original deadline and route order. Preflight exclusions do not consume retries. Stop on all other failures or uncertainty.

Accept timely terminal output only after checking events, exit, result and scoped diff or unchanged baseline. Report model, effort, prices for free routes, fallback cause, session, terminal status, result, changed paths, validation and blockers. Prefer standard speed unless Fast is requested. Inherit configured speed and disclose unavailable controls if no selector exists.
