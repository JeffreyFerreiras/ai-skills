---
name: little-helper
description: Delegate one tiny, precisely specified job. Select a model by task, preferring its eligible free OpenCode route. Honor explicit model, provider and effort choices. Use for narrow helper tasks, not general implementation, open-ended research or independent review.
---

# Little Helper

Delegate one precisely scoped job that can be interrupted safely. The parent plans
it and verifies the result. Do not use this for independent review or Laya, and do
not dispatch merely because this skill is being edited. Narrow broad work before
choosing a stronger model.

## Select

Use a separate session. If another workflow called this one, its routing, deadline
and repair rules win.

Before sending data, including on session reuse and retries, verify the CLI
version, current model listing and metadata, availability, tools, limits, effort
syntax and prices. For external routes verify the exact release behind any ID
or alias and current authorization for the route and all data the worker could
access. Check provider and intermediary data use, training, retention and region
against workspace and user restrictions. Verify missing evidence with the
provider. Exclude unverified or conflicting routes. Never change global settings
or credentials.

Honor explicit model, runtime, provider and effort choices independently, including
user exceptions to effort floors. Require a supported variant. Reject every GPT-5.6
variant and all deprecated routes, including `opencode-go/muse-spark-1.3-contributor`,
even if listed or pinned. For a Muse Spark family request, choose only a verified
eligible Spark from the live listing. Never invent an ID. If a pin is unsupported
or ineligible, or no eligible Spark matches the request, stop and report the gap
without substitution.

For automatic selection, start at the most demanding task type that applies and
consider only that model or stronger ones. Leave broad implementation, design
ownership and independent review to their own workflows.

| Task | Model order within the task type | Standalone packet limit |
| --- | --- | --- |
| Discovery, mechanical edits, routine implementation, tests or scoped research | `opencode/muse-ember-1.1-free`, then `opencode-go/muse-ember-1.1` | 120 s |
| Complex implementation step | `opencode/deepseek-v4.1-flash-free`, then `opencode-go/deepseek-v4.1-flash` | 180 s |
| Subtle bug, difficult diagnosis or other difficult reasoning | `opencode-go/minimax-m4` at `max` | 480 s |
| Bounded architecture or cross-component question | Native balanced tier | 480 s |
| Critical decision support or two rejected submissions | Native top tier | 480 s |

The native tiers set the model family and effort on the current host:

| Tier | Codex | Claude |
| --- | --- | --- |
| Balanced | Latest compatible Sol at `high` | Latest compatible Opus at `medium` |
| Top | Latest compatible Astra at `xhigh` | Latest compatible Opus at `high` |

Use Claude Fable only when the user selects it.

Within the selected model, check the free route first, then its eligible Go
equivalent, then stronger models in table order.

**Free routes.** Verify zero input, output and applicable cache charges, regional
availability and [current data terms](https://opencode.ai/docs/console/models/#privacy).
Both offers are temporary. Muse Free retains data for 30 days and has regional
limits. DeepSeek Free has zero retention. Neither uses requests for training. Skip
every route whose terms conflict with the task's data. Default to at least `high`,
and to `max` for complex work, ambiguity or when only `max` has enough evidence.

**Go routes.** Use Go only when current evidence confirms included usage with no
paid overflow, and explain the fallback. Default the three listed routes to `max`.
Skip the pool on a confirmed shared limit.

**Other routes.** Other OpenCode routes require the user to select them. Muse Spark
defaults to at least `xhigh`. Native agents need authorized, verified included
access. Codex agents default to at least `high`, and Claude agents use the effort in
the tier table. For any other pin without an effort, use a supported route default.
Never infer capability or speed from a label alone.

## Execute

For new native agents, honor user model, family and effort pins over tier
defaults. From the host's agent options or catalog (`list_agent_models` on
Codex), pick the newest model supporting the role, tools and effort. Compare
versions numerically within the family. Listed aliases like `opus` suffice
unless a version is pinned.

If presets or defaults conflict, set model and effort on a configurable
agent with the same role limits and fresh context (`fork_turns: "none"` on
Codex, non-`fork` on Claude Code). Never downgrade silently.
If the host cannot confirm or honor the choice, report it and follow
the route rules above.

Record a scoped baseline, then send a packet with only:

- the objective, one to five steps, and the workspace
- permitted paths and actions, exclusions and stop conditions
- the deliverable, one focused acceptance check and the report format
- the model and effort rationale, and price evidence
- the start time and absolute deadline

Tell the worker to preserve others' edits. Forbid subdelegation, extra research,
scope expansion, background work, unrequested retries, commits, pushes and publishing.

For OpenCode, start a fresh private session with `opencode run` in the intended
workspace. Use `--model provider/model#variant` on v2, or verified `--variant` syntax
on older versions. Use `--agent build` unless another is specified, `--auto` unless
the user asked for manual approval, and `--format json`. Pass the packet as data.
For a native agent, use the host's agent tool (`spawn_agent` on Codex, `Agent` in
Claude Code).

Reuse a session only when it is idle, its last work finished cleanly, and its
runtime, model, effort and scope match the related job. Recheck free pricing and send
a new packet to the exact session ID or through the host's follow-up tool
(`followup_task` on Codex, `SendMessage` in Claude Code). Never reuse abandoned or
uncertain work.

## Keep the deadline

Set the deadline from the task type just before the first dispatch. It includes
startup and availability retries. Respect any tighter user or workflow deadline.
Limit waits and process trees to the time left. At expiry, mark
`ABANDONED_TIMEOUT`, stop the identified process tree or native agent and verify
that it ended. Report possible effects and unknown state, and reject late results.

Retry automatically once, and only for a confirmed availability failure after the
worker has exited with no effects. Use the same job, a fresh session, the original
deadline and the route order. A route excluded before dispatch does not use the
retry. Skip failed routes until recovery is confirmed. Do not retry timeouts,
uncertain state, permission failures or unsafe effects.

## Correct rejected work

If a submission fails its original check, first verify that the work caused the
failure and that the diff or deliverable is safe to hand off. Keep useful edits.

1. After the first rejection, send a fresh correction packet to the next eligible
   stronger step after the actual worker: Muse, DeepSeek, M4, balanced tier, top
   tier. Moving the same model from free to Go is not an escalation.
2. After the second rejection, go straight to the top tier.
3. Stop after a top-tier rejection or when nothing stronger is eligible.

Each packet carries the failing evidence and current state with the original scope
and check. Count one rejection per submission and allow at most two corrections per
deliverable. Use the new model's time limit without lowering the task's class. Keep
any outer deadline, tighter repair budget, pin, fixed assignment or writer lock, and
return the failure to a required owner instead of switching. Do not escalate
unrelated failures, uncertain outcomes or a changed brief.

## Accept and report

Accept output only when it finished on time and you have checked its events, exit
status, result, and scoped diff or unchanged baseline. Report the model, effort,
free-route prices, fallback cause, session, status, result, changed paths,
validation, corrections, total elapsed time and blockers. Use standard speed unless
the user asks for Fast. If the host has no speed control, say so.
