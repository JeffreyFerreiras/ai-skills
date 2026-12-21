# Local Rust orchestration engine

**Windows x64 · 0.3.0 · Bundled with the repository skill**

[Harness verification and migration](harness-results.md) · [Skill dispatch](../../skills/orchestrator-mode/references/rust-jobs.md)

[Steer an OpenCode session](dialog.md) ·
[GLM-5.4 live results](dialog-results.md) ·
[Build and run the prototype](prototype.md) ·
[Initial GLM-5.4 measurements](benchmark.md) ·
[Original acceptance results](acceptance-results.md) ·
[Hardened build results](hardening-results.md) ·
[Windows packaging](packaging/README.md)

Version 0.3.0 supports OpenCode, Codex CLI, Claude Code and Cursor Agent dialogs. The Rust supervisor can
interrupt streaming output, queue a follow-up, show live text, acknowledge
each reply and restore the conversation under a new supervisor.
Each supervisor runs one worker. A shared journal coordinates concurrency,
write claims, retry deadlines and exclusive event claims. The trusted lead
must now provide [launch approval](prototype.md#first-job-and-approval).
A user profile keeps its previous version until a separate sync.

A Codex Desktop user should be able to delegate a bounded job, leave the
chat idle, and come back to the result or a specific request for input.
The worker must remain accountable to the originating chat throughout.
A crash, lost reply or retry must never silently repeat work.

[Herdr source audit and measurements](herdr-audit.md) ·
[Acceptance criteria and benchmark plan](acceptance.md)

## Decision

The repository's [orchestrator-mode](../../skills/orchestrator-mode/SKILL.md)
uses one short-lived Rust supervisor per local CLI job. Codex, Claude and
Cursor use their own structured protocols over private pipes. OpenCode
uses an authenticated, temporary loopback server. Native Codex subagents
keep their host-managed delivery. The skill ships no Herdr or ConPTY files.
The historical benchmark controls are available only with a separately
supplied baseline. See [the verification notes](harness-results.md).

The first release excludes terminal rendering, arbitrary key injection,
remote machines, templates, auto-updates and a public command server.
No change to the graph, Little Helper or model catalogs is required to
evaluate the prototype.

## Business requirements

| ID | User outcome and governing rule | Proof |
|---|---|---|
| B1 | Install the skill once on another Windows x64 machine. No engine installer, service, runtime download or global Herdr configuration. | A01, A13 |
| B2 | Run the exact worker the lead authorized. Preserve model pins, effort, included-only billing, working directory, allowed actions and review independence. | A02, A04, A08 |
| B3 | Start one execution per approved attempt. Allow independent work to overlap while protecting conflicting edits and serial included Go use. | A03, A04 |
| B4 | Distinguish completion, a request for input, failure, cancellation and an unknown outcome. Preserve enough evidence for the lead to assess the work. | A05–A08 |
| B5 | Notify the originating chat while busy or idle, with no worker-controlled instructions in the notice. Keep results retrievable if delivery fails. | A06, A09–A11, A14 |
| B6 | Bound resource use and clean up only owned processes and records. Never abandon work or silently restart it after an interruption. | A07–A12 |
| B7 | Protect working workflows during rollout. Adopt the replacement only if measured operational benefits justify maintaining it. | A13–A15 |

The skill decides **who may do what**. It validates the user's authority,
model catalog, prices, provider limits, tool permissions, retry eligibility,
review roles and final evidence. The engine enforces **how one approved job
runs**. It cannot infer billing or approval from a model name, and it cannot
grant missing permissions. Policy stays in the skill and
[Little Helper](../../skills/little-helper/SKILL.md). Their configuration can
change without rebuilding the executable.

## Intended structure

One independent Cargo package under `core/orchestration/`, one public CLI
named `orchestrator.exe`, and a library with the lifecycle rules. No root
workspace conversion or dependency on the existing graph. The names below
describe the intended boundaries. See the prototype guide for the current files.

| Boundary | Responsibility |
|---|---|
| Job rules | Identity, valid transitions, deadline and concurrency decisions, evidence completeness and notice eligibility. Pure Rust data and functions. |
| Use cases | Submit, supervise, receive, acknowledge, cancel, reconcile and remove. Own the contracts for the clock, worker process, job store and notifier. |
| Adapters | Windows process containment, OpenCode event decoding, local SQLite transactions and Codex queue invocation. Translate external formats before applying job rules. |
| CLI | Validate versioned input, capture the originating Codex context, resolve trusted executables, assemble adapters and return machine-readable receipts. |

Dependencies point inward. A provider parser produces facts such as
`NeedsInput` or `ProviderFailed`. Job rules never parse a terminal, query
SQLite or invoke a CLI. Start with Rust's standard library, typed JSON,
Windows bindings and embedded SQLite. The [graph crate](../../skills/software-engineering-graph/Cargo.toml)
already demonstrates bundled SQLite in this repository. No shared framework,
network listener, Python wrapper or mandatory async runtime is proposed.

## Execution and ownership

```text
Codex lead in Desktop or Herdr
    │  approved job on stdin
    ▼
orchestrator submit ── launch receipt ──────────────────────────► lead
    │  private handoff
    ▼
bounded supervisor ── owns Windows Job Object ──► OpenCode worker
    │                   ◄── stdout events and separate stderr
    ├── commit job state, report and pending notice together
    └── send fixed notice through Codex queue ────────────────► same thread
                                                                │
local journal ◄──────── receive, verify, acknowledge, remove ─────┘
```

1. **Reserve before launch.** The lead generates and records a job ID,
   attempt ID and absolute deadline before calling the engine. The CLI
   requires a valid host thread ID. Notifications also require a local
   Desktop or Herdr origin. The CLI takes the destination from the host
   environment. Validate protocol, executable identity, queue availability,
   workspace and skill decisions. Atomically reserve the attempt and
   concurrency slots. Return the existing receipt for an identical request.
   Reject changed inputs.
2. **Hand off once.** Start the same binary in a private supervisor mode.
   Transfer the validated packet over a one-use inherited pipe. The
   supervisor must verify the reservation and claim it exactly once.
   Return a launch receipt only after the supervisor commits the startup
   state. If the caller loses that reply, query the original attempt.
   A launch that cannot survive the Desktop tool shell ending fails the
   rollout gate. Fall back before launch only when no worker can have run.
3. **Own the process tree.** Use a non-inheritable, kill-on-close Windows
   Job Object. Prefer atomic job assignment at process creation using the
   Windows job-list attribute, with the primary thread suspended until
   ownership and launch evidence are recorded. Allow only the intended
   pipe handles to be inherited. Refuse breakaway. If nested job constraints
   prevent containment, fail before worker code executes. Keep live handles,
   creation times and owner identity. Never reconstruct permission to kill
   from a saved PID.
4. **Observe streams directly.** Invoke the approved absolute OpenCode
   executable with an argument vector, private server (`--standalone`),
   JSON events, explicit model and variant and the approved agent. Preserve
   the skill's approval policy. Never add `--auto` independently. Reject
   an unsupported invocation instead of routing through an arbitrary shell.
   Give the worker a minimal environment with only required provider access.
   Do not pass callback credentials, the thread binding or journal handles.
5. **Supervise until settled.** Drain stdout and stderr concurrently while
   a separate control path enforces deadline and cancellation. A blocked
   callback process cannot delay worker cleanup. On expiry, cancel the owned
   tree and drain bounded evidence. Confirm no remaining owned processes
   before releasing capacity. Preserve the original outcome if cleanup fails
   and mark settlement unknown. A cleanup failure bars retry.
6. **Notify and finish.** Persist the outcome and notice before invoking
   Codex. Each supervisor can outlive the submitting command, but only for
   the worker budget, bounded teardown and bounded notice delivery.
   Exit once settled. No service remains to guarantee delivery after a crash.
   The next invocation reconciles unfinished records before accepting new work.

### Proposed interface, version 1

Each invocation reads one typed request and returns one JSON response.
Failures include a stable reason, the last durable state when available and
whether execution might have started. Reject unknown versions, duplicate
fields and invalid IDs. These operations are a proposed contract, not
commands available for use.

| Operation | Input and result |
|---|---|
| `submit` | Input includes orchestration, job and attempt IDs, backend version, verified workspace and access scope, model and effort, approval policy, billing eligibility, serialized resource claims, start and deadline, and the packet. Return the immutable binding, request digest, owner instance and current state. |
| `status` / `pending` | Query one attempt or enumerate the current thread's outstanding jobs, notices and reconciliation failures. Include monotonically increasing per-attempt sequence numbers. |
| `receive` / `ack` | Present the binding and event ID. Claim a short read lease, fetch the versioned report, and acknowledge the same event after the lead has verified it. A stale claim can be reclaimed. Acknowledgment never authorizes work. |
| `cancel` | Commit a cancellation request for an exact attempt. Only its live supervisor acts on it. Report pending until termination is confirmed. |
| `remove` | After settlement and acknowledgment, purge the payload for this attempt and retain a minimal deduplication record. Never accept a caller-supplied deletion path. |

Use opaque random 128-bit IDs. Bind an attempt to the current Windows user,
Desktop thread, orchestration, job, workspace identity and request digest.
Resolve paths before comparing them. Tag receipts with the engine version
so upgrades can drain old jobs. Keep arguments containing secrets out of
the protocol. Use an approved adapter input channel for task content.
If the CLI only accepts a positional prompt, disclose process-list exposure
and prohibit sensitive content on that route.

### State and delivery rules

| Dimension | Rules |
|---|---|
| Execution | `reserved → starting → running → settled`. A live job may move between running and blocked. Settled outcomes are completed, blocked-on-exit, failed, cancelled or timed out. Lost ownership or an ambiguous side effect produces unknown pending reconciliation. |
| Evidence | Keep process exit, provider outcome and report completeness separate. Completion requires a timely exit 0, a matching successful final provider event and a complete final report. The lead still checks the scoped work. |
| Deadline | Preserve the original UTC deadline, capped from first dispatch at 600 seconds (10 minutes) for every class, including contention and retries. Derive a monotonic remaining budget and enforce the earlier expiry. A clock rollback cannot extend it. Use a separate bounded cleanup and notification allowance, never extra model time. |
| Admission | One transactional reservation per attempt. Serialize included Go work across the orchestration. Honor the lead's cap. Allow readers to overlap. Serialize overlapping writes and ambiguous ownership, including aliases of the same workspace. Unknown settlement retains the conflicting claim. |
| Notification | A unique event key combines attempt, sequence and kind. Persist `pending → sending → accepted → acknowledged` independently of execution. Allow a verified acknowledgment to arrive before the queue process exits. Never downgrade it. A missing acknowledgment is not a failed job. |
| Recovery | A known failure before submission stays pending for explicit recovery. A possible submission with no definitive receipt becomes uncertain. Never blindly resend or rerun. A stale supervisor claim triggers identity and liveness checks, not automatic takeover. |

**Blocker semantics.** Reassemble fragmented UTF-8 and JSON lines. Only
validated provider events and the designated assistant response stream
can report a blocker. Recognize a leading `BLOCKED:` there, including a
split prefix. Ignore echoed prompts, tools, stderr and quoted history.
Keep one notice per continuous blocker. Distinguish genuine resumed work
from another fragment of the same response. A final unanswered blocker
supersedes exit success. A provider error is a failure. Never synthesize
approval or send keys. Without an observable signal a silent job can only
be classified at timeout.

**Example.** A worker asks for a missing box capacity and exits. Store a
blocked outcome and one notice. The next Desktop turn retrieves the
question, acknowledges the receipt and asks the user. A later answer
can authorize a new, linked job. Never treat an acknowledgment as the
answer, silently restart the first attempt or charge for a second call
because delivery was slow.

**Codex delivery.** Resolve a trusted, compatible local Codex CLI during
preflight. Prefer a directly verified executable. A wrapper is eligible
only if it preserves the same account, configuration and argument semantics
and meets deployment policy. Run `codex queue --thread … --message … --resume`
once per pending event with a fixed template, validated IDs and an enumerated
outcome. Herdr leads provide `HC_TERMINAL_ID`, `HC_TERMINAL_SOCKET` and
`HC_SCOPE`. Rust still queues to `CODEX_THREAD_ID` so the notice follows the
conversation when the terminal switches chats. Capture return status, warning
and queue ID when available. Never include the result, worker-supplied
destination, secrets or shell text.
A queue write can succeed while resume fails. Only a verified matching
receipt proves retrieval. Exactly-once chat delivery cannot be guaranteed
across the external queue and local store. Expose pending work on the next
lead turn and handle repeated notices idempotently.

**Storage and trust.** Use one local, per-user database below the user's
private application-data directory, outside Git and skill discovery.
Keep short transactions for attempts, ordered events, reports, admission
claims and pending notifications. Never hold a write transaction across
a process launch or callback. Apply user-only filesystem access plus
required OS access. Avoid shared temp files and reject redirected paths.
Limit retained payloads, redact diagnostics and record truncation. Proposed
initial bounds are 1 MiB per event, 8 MiB of stdout and 1 MiB of stderr per
attempt. Continue draining after limits. Fail closed on an incomplete final
record. Remove acknowledged payloads explicitly, keep deduplication IDs for
seven days and reject expired launch packets. Surface unacknowledged records
and storage pressure to the user. Never evict them silently. The journal
does not defend against arbitrary code with the same account permissions.
Preserve the worker's actual sandbox and never treat path checks as one.

## Packaging and migration

Build from [this package](packaging/README.md) and replace the skill's
Windows release files as a unit. Verify the executable, notices and
manifest with the [relocation test](../../skills/orchestrator-mode/tests/test-rust-job.ps1).
Run a callback test only in a dedicated new test chat. Keep previous
job receipts and state separate. Resolve in-flight work with its original
supervisor before switching any user profile. Never submit the same job
to a second backend because delivery is uncertain. Profile sync and
publication are separate actions.
