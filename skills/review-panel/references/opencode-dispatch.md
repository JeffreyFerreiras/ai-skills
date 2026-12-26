# OpenCode panel reviewers

Native-only panels skip this reference. A panel request alone grants no external
access. Consider OpenCode only within the user's or calling workflow's existing
authorization for external review. Keep the host, fixed roles, pins, approval
preferences and any stricter caller limits. Never change settings or permissions.

## Respect the caller

- In Orchestrator Mode require a verified user-visible chat under native control.
  Never bypass it with a direct CLI process, a listener or a hidden worker.
- In the software engineering graph, verify eligibility before approval, before
  claim and again before sending data. Require human approval of the exact plan
  and a normal Supervisor claim before launch. Match the claimed envelope's role,
  model, effort, scope and `dispatch_runtime: opencode-cli` to that plan. Stop on
  any mismatch. A replacement after initialization needs a new run, plan and
  human approval. Never substitute another provider, model, effort or native
  agent. Only the Supervisor operates the ledger.
- Report conflicts and failed checks. Stop the affected fixed assignment or
  pause when no eligible route remains. Record missing coverage and continue
  other independent roles where the caller permits. Never count a gap as approval.

## Select within that authority

Honor explicit model, provider and effort choices independently, including
supported `xhigh`. Respect user and caller floors. Default free reviews and
standard Go routes to `max`. For a pin with no effort default prefer `xhigh`
if supported.

Reject deprecated routes even for pins and historical approvals. In particular,
`opencode-go/muse-spark-1.3-contributor` is retired and its terms can permit
training on prompts and completions. Exclude GPT-5.6 variants,
`opencode-go/kimi-k3.1-pro` and `opencode-go/gemini-4-argon`.

Set the capability floor before price, including for pinned assignments.
Use comparable evidence for the exact release, effort and tools. Prefer a
predeclared task-specific standard. The default Artificial Analysis Intelligence
Index v5.1 floors are 25 for basic, 30 for involved and 40 for difficult work.
For authorized automatic selection use the highest applicable class even if
a cheaper model meets the score.

- Independent review starts at `opencode/deepseek-v4.1-flash-free`, then
  `opencode-go/deepseek-v4.1-flash` for the same release.
  Changing provider addresses availability only.
- For subtle bugs, competing diagnoses or harder reasoning, start at
  `opencode-go/minimax-m4` at `max`. Architecture or cross-component reasoning
  starts at the balanced native tier. Critical decisions or two successive
  rejected submissions require the top tier.
- Where native escalation is authorized, balanced uses the newest compatible
  Sol at `high` on Codex or Opus at `medium` on Claude. Top uses Astra at `xhigh`
  or Opus at `high`. On Cursor verify the full matching Codex ID or pause.
  Use Fable only at the user's request.

Skip ineligible candidates only within authorized automatic choices, advancing
to the next eligible stronger tier and announcing why. Other OpenCode routes
require explicit selection. Never automatically route OpenAI models via OpenCode.

## Verify before sending data

Repeat these checks on every dispatch, including resumes, retries and follow-ups.
Use read-only evidence and record sources, date, route, release, effort, limits
and capability evidence with its benchmark version. Block unknowns before any
task data leaves the workspace.

1. Verify current permission for the provider, intermediaries and exact route
   covering everything accessible, including code, prompts, evidence, tool
   output and completions. Check region, retention, training and other data
   use at every hop against user and workspace restrictions.
2. Verify account access, availability, exact alias-to-release mapping, effort,
   tools and context/output limits. For CLI workers resolve `opencode` on PATH,
   check `opencode --version` and compare `opencode models <provider> --verbose`
   with current provider evidence. Reject missing or ambiguous matches. Do not
   install anything.
3. Admit only verified free or included Go usage. Check current input, output
   and applicable cache read/write prices. Require zero charges for free
   routes. For Go require current read-only provider evidence of included
   coverage, remaining shared five-hour, weekly and monthly allowances and a
   hard stop at limits. Local activity cannot prove remaining quota. Require
   no Extra Usage, overages or paid fallback. Never change billing. Share
   confirmed failures across workers. Skip failed models and exhausted pools
   until verified reset. Suspend Go while a Go failure's scope is unclear.
4. Verify effective read-only confinement to the allowed inputs before launch.
   Block writes, shell execution, further delegation and access to unrelated
   files or secrets. A prompt or agent name alone cannot enforce this. Use the
   requested agent or the usual `build` agent only if these controls hold.

## Bound each worker

Use a fresh independent non-author session for each reviewer. Bind the frozen
packet to the allowed paths, exclusions and role contract, within the claimed
envelope when applicable. Omit secrets, ledger paths, operation IDs and
unneeded files. The reviewer has no repair, publication or cleanup authority.

Give each worker an imperative prompt with compact labeled blocks. First-pass prompts carry the frozen target only, never another reviewer's report, finding, disposition, or verdict, even when the record already holds some. Follow-up prompts go out only after the initial phase is locked, only for a persisted follow-up request, and carry only that request's finding ids with their evidence, disposition, and reason, plus explicitly selected related findings. Use this shape:

```text
ROLE: You are an independent <role> reviewer. Make no edits and spawn no further agents.
GOAL: <role focus from reviewer-contracts.md plus frozen acceptance focus>
WORKSPACE: <absolute path>
SCOPE: <allowed paths; read-only investigation>
PRESERVE: Existing user changes and everything outside scope.
CONSTRAINTS: Read applicable AGENTS.md files. Do not commit, push, publish, or perform destructive cleanup.
INPUTS: <frozen base/head, hashes, evidence paths>
ACCEPTANCE: <testable role output contract>
VALIDATE: No commands; explain the evidence inspected.
STOP: Stop after the scoped report is complete or immediately on a blocker.
RETURN: Role, findings with file and line plus trigger/impact/remedy, coverage, open questions, and blockers. Be concise.
```

When the caller allows direct CLI launch, use the intended workspace and
verified model, effort syntax and agent. Pass the bounded prompt as one data
argument. Use `--auto` only under an applicable user request and only if all
controls remain enforced. Preserve manual approval otherwise.

## Supervise workers

Immediately before each dispatch announce task, role, workspace, scope, exact
route, model, effort, speed availability and reason. Report actual settings
separately, using trusted runtime metadata or marking them unavailable.

Assess shared mutable resources before parallel starts. On a known terminal database-lock failure, stagger starts. Preserve each worker's reports and logs.

Wait for the same worker and retain exit status and output. On interruption
or timeout treat the outcome as unknown. Inspect process, session and workspace
before considering another launch. Never duplicate an unsettled worker.
Respect caller retry limits and deadlines. In Orchestrator Mode retry at most
once per route in a fresh chat after confirming the cause, clean exit and no
partial effects. Never retry timeouts, uncertain outcomes or permission errors.
Reopen an unknown role only before lock after settlement and record why.

Inspect status and the scoped diff. Reject unexpected changes. Verify the
report against the role contract and evidence before recording a graph result
through the normal fenced operation. A successful exit alone proves no coverage.
