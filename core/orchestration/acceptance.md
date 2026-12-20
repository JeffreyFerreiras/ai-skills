# Acceptance criteria for the Rust orchestration engine

**Defined before implementation · 2026-12-20 · Windows x64**

These are release gates for the [design](README.md). The [hardened build results](hardening-results.md)
record current evidence and open gates. The [source audit](herdr-audit.md) distinguishes prior
observations from new targets. No result from a simulated receiver counts
as evidence of a live Desktop wake.

## What must work

| ID | Scenario and stimulus | Required observable result |
| --- | --- | --- |
| A01 | Relocate the skill to a path containing spaces and non-ASCII characters on a clean Windows x64 account. Remove Herdr, development tools and global skill directories from discovery. | The packaged executable runs a Rust fixture to completion, retrieves its report and cleans up without a download, service, registry setup, Python, PowerShell, Rust toolchain, ConPTY bundle or Herdr. A missing external worker or Codex CLI yields a specific preflight error before worker launch. Repeat with the supported CLIs installed. |
| A02 | Submit a job with the wrong thread, invalid workspace, changed executable, unsupported effort, expired deadline, incompatible protocol, missing permissions or unverified billing. | Each invalid input produces a typed rejection and zero worker starts. A valid job preserves exact model, variant, approved flags, workspace and arguments, including quotes, empty arguments and Unicode. A literal shell expression stays data. No fallback model or account changes. |
| A03 | Race 16 submissions of one attempt, drop the first launch reply, then repeat with changed parameters. | One worker starts. Identical callers recover one receipt or a pending reservation. Changed parameters conflict. An uncertain launch never starts a second worker. Replaying an ID after cleanup cannot recreate that attempt during the documented deduplication window. |
| A04 | Submit four independent jobs, two conflicting writers and two included Go jobs in one orchestration. | Independent authorized jobs overlap up to the supplied concurrency cap. Conflicting writes and Go executions never overlap. Cancellation or loss of one worker leaves unrelated jobs alone. Another chat cannot inspect, cancel or acknowledge this chat's work. |
| A05 | Feed fragmented OpenCode JSON lines, multibyte characters, tool output containing a fake blocker, a provider error followed by exit 0, truncated JSON, a missing final event and a nonzero exit. | Correct deltas assemble in order. Only the worker's designated assistant output can signal a textual blocker. Invalid, missing or contradictory evidence never yields a successful completion. The report includes the session ID when available, exit information, completeness and reason. |
| A06 | Emit a real blocker, hold the worker open, repeat that blocker, then resume and finish. Also test a blocker immediately followed by exit and a silent hang. | The live blocker reaches durable state before exit. A continuous blocker produces one notice. A distinct later completion has its own event. An unanswered blocker followed by exit yields one blocked outcome. Silent hangs time out. No approval, keypress or automatic answer is sent. |
| A07 | Expire or cancel a worker that spawns a grandchild while stderr floods, the callback is hung, or its parent process dies. Inject failure before containment and at each launch boundary. | No worker code runs before containment. The owned tree stops, including descendants, and a separate control process survives. Cancellation is idempotent. On failure to prove termination, report unknown and prevent retry or cleanup. Never kill by PID alone. |
| A08 | Spend part of the 150-second budget in preflight and contention. Inject clock changes, a late exit and a confirmed provider availability failure. | Time spent from first dispatch, including retries, consumes one budget. At expiry supervision starts termination independently of delivery. Late output stays evidence only. An authorized retry needs a fresh attempt, remaining time, proven settlement and the lead's no-effects decision. The engine never chooses a replacement. |
| A09 | Crash before and after launch, final persistence, notice submission and receipt acknowledgment. Simulate a full disk, corrupted record and two simultaneous readers. | A committed outcome survives restart. Reconciliation returns the last verified facts or unknown, never invented success. An uncertain send is not repeated. Only one reader can claim an event concurrently. Repeated acknowledgment is harmless. Unacknowledged reports remain discoverable in the original thread. |
| A10 | Send output larger than the configured caps, secrets in diagnostic text, a forged job ID, another thread's ID and instructions to run commands. | Memory and storage remain bounded. Pipes still drain. Truncation is explicit. Queue payloads contain only the fixed template, validated IDs and allowed status. No raw results, credentials, arbitrary paths or instructions enter notifications or diagnostic logs. No untrusted value changes the target or executes. |
| A11 | Simulate queue acceptance with a resume warning, a known pre-send failure, a timeout after possible acceptance, duplicate notifications and a missing receipt. | Record launch, acceptance, warning, uncertainty and acknowledgment separately. A warning alone never causes a resend. No blind retry, duplicate work or claim of delivery. The lead can recover by listing and reading pending reports. |
| A12 | Retrieve, acknowledge and remove a finished job. Repeat against a live job, wrong receipt, tampered identity, path redirect and unrelated files in the state root. | Only the verified settled job's payload is removed. Live, uncertain, unacknowledged and foreign records survive. Cleanup leaves a minimal deduplication record. A second removal is harmless. No residual worker, supervisor, listener, timer or scheduled task remains after the run. |
| A13 | Exercise native Codex subagents, the existing interactive CLI workflow and a previous Herdr job during a trial deployment. | Native results still use native delivery. Interactive attachment, steering and reply acknowledgments still work through the legacy path. Old jobs drain through their original backend. Switching back affects only new jobs. No paid task runs on both backends. |

## Live delivery gate

**A14.** In an explicitly authorized test chat, repeat a missing-input task and
a completion task with the same pinned model and effort as the comparison.
Use an approved fixture that delays the report until after the previous turn.
Exercise both a busy chat and an idle chat. Test one worker at a time on an
included Go route. Keep real credentials out of fixtures and reports.

For each idle case, require the same thread ID and event ID across the launch
record, fixed notice and receipt. Independently check the previous turn ended
before queue submission, the matching turn started afterward, and the lead
retrieved and relayed the right result once. Exclude manual input, scheduled
wakes and other pending messages. A busy-chat notice must survive to the next
eligible turn. Record queue warnings even on success. Inconclusive ordering,
an absent wake or an unverified target leaves this gate open.

Run a separate CLI-disconnected case. The engine must retain the report and
expose the delivery failure without starting another server or taking over
the user's conversation. If live access is unavailable, leave A14 pending.

## Performance experiment

**A15.** Compare three candidates on the same machine and versions. Use the
current Herdr workflow, the same workflow with only the trusted Codex CLI
launcher changed, and the proposed engine with that same CLI. This separates
the benefit of removing PowerShell startup from replacing Herdr.

1. Build Rust fixtures for completion, a blocker held open for 3.5 seconds,
   a silent job, cancellation and an output flood. Use deterministic input.
   Run 30 measured repetitions per scenario per candidate, rotating order.
   Record cold startup separately. Report counts, median, nearest-rank p95,
   peak combined working set, CPU time, process count and retained bytes.
2. Timestamp worker emission, engine receipt, committed report, callback
   start, queue return and observed next turn. Use one monotonic clock for
   local intervals and UTC with stated precision for cross-process evidence.
   Include failures and timeouts in the denominator. Separate provider time,
   queue acceptance and actual Desktop wake latency.
3. Proposed local targets are p95 at most **250 ms** from complete blocker
   line to committed blocker, p95 at most **100 ms** from normal exit to
   committed outcome, and no missed or duplicate outcomes. Require termination
   to begin within **250 ms** of expiry and the fixture tree to disappear
   within **2 seconds**. These allowances never extend useful work.
4. Repeat the earlier six-job GLM-5.4 scenario only with authorization and
   verified billing. Keep identical model, effort and tool permissions.
   Use the same captured output for cross-backend replay. Do not infer
   statistically reliable tail latency from six live samples.

**Decision rule.** Require A01–A14 plus the local A15 targets. Also require
either at least a 25% reduction in median supervisor CPU time or a 25%
reduction in peak combined working set versus the direct-CLI Herdr control
on the same fixture mix, without more than 10% regression in the other
resource. Count the full process tree, exclude the model service and report
the absolute differences. Repeat borderline results. These are proposed
investment thresholds, not measured benefits. If only the launcher change
helps, keep Herdr. Removing the interactive backend requires a separate
parity decision even if every Desktop gate passes.

## Evidence required for a release decision

Retain the source revisions, tool versions, package digest and licenses,
machine and host constraints, fixture definitions, sanitized event traces,
sample timings, failure counts and a pass/fail/pending entry for each ID.
Run Rust unit, integration and process tests, formatting and lint checks,
the relocated package test and the current skill and link validators.
Demonstrate rollback on an in-flight job. No implementation or cutover is
authorized by this document.
