# Herdr Core source audit

**2026-12-20 · Scope** Local Windows x64 workers, Desktop callbacks and
the existing interactive CLI. This is a targeted source review, not a
security audit of every upstream feature. [Design](README.md) ·
[Acceptance criteria](acceptance.md)

## What we verified

- Checked out [Herdr Core v0.1.23](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/Cargo.toml), commit
  `d21484342a1431b018f41e753b328ad049983649`, dated 2026-12-01.
  The [crate manifest](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/Cargo.toml) confirms
  Rust, Tokio, Ghostty VT and Windows bindings. Changing languages cannot
  explain a speedup. The proposed change removes work and process boundaries.
- Verified the [official Windows x86-64 release manifest](https://releases.herdr.dev/core/0.1.23/manifest.json)
  and ZIP SHA-256 `453e31fdb4827b087ae0e8e596e73882fe66be0d6c9e9d27afe4a90f8b31d723`.
  All six files in the [current bundle](https://github.com/JeffreyFerreiras/ai-skills/tree/316dc83ec3b0ab788c0c2ccf3ee04c4a5beeeabd/skills/orchestrator-mode/bin/windows-x64/)
  matched upstream file hashes, including `herdr-core.exe` renamed to
  `hc.exe` (SHA-256 `8694237ae5e205e4c625aa1dbb8d3eb232f4d14e8b718ef7015f276c53d0a50a`).
  They total 12,045,230 bytes. This verifies distribution identity, not a
  reproducible source build. No upstream code was built or run for this review.
- The archive also supplies a standalone [Apache-2.0 license](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/LICENSE).
  The current bundle includes Apache terms within the third-party notices
  but omits that standalone file. Preserve the original license and notices
  in any future Herdr distribution. If adapting source, review attribution,
  modification notices and dependency licenses separately. This proposal
  calls for an independent implementation with no copied upstream source.
- Reviewed ai-skills at `316dc83ec3b0ab788c0c2ccf3ee04c4a5beeeabd`.
  The callback scripts match the earlier benchmark revision `ad99551`.
  Model routing has since changed. GLM-5.4 is a historical test pin, not
  the automatic routing policy.

## Follow one job through the source

| Stage | Observed upstream behavior | What the skill needs |
|---|---|---|
| Terminal launch | [terminal_run and start](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/api/run.rs#L91-L206) resolve the parent and workspace, create a registry entry, allocate a virtual screen, send a spawn request to a holder and wait for its answer. | Keep explicit ownership and pre-launch identity. Reject ambiguous retries. A one-shot JSON worker needs no screen. |
| Lifetime | [holder.rs](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/holder.rs#L1-L12) owns PTYs and drains output across core restarts. [Terminal finish](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/terminals.rs#L344-L369) can schedule a restart for kept jobs. | Continue after the caller returns. A supervisor crash must preserve evidence without restarting a potentially paid or mutating worker. |
| Headless path | [machine.exec](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/exec.rs#L133-L225) already runs with pipes, a timeout, concurrent stream capture, group termination and an exit result. [Capture](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/exec.rs#L250-L276) keeps draining past its retention cap. | Closest reference for execution. Its final response alone cannot deliver a live blocker. Parse complete structured events as bytes arrive. |
| Windows containment | [Windows exec](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/platform/windows_exec.rs#L130-L199) starts suspended, checks job assignment and resumes. [Terminal creation](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/platform/windows.rs#L1008-L1063) uses a different job configuration including breakaway. | Use the headless semantics. Require atomic containment before execution, no breakaway and verified teardown. Do not assume every terminal process has identical containment. |
| Status and waits | [Status](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/status.rs#L1-L38) comes from program-supplied OSC 7501 records. [Wait](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/wait.rs#L177-L228) can stop on a change, matched output or timeout. | Process exit, a request for help and usable output are separate observations. A timeout is never evidence that the worker is gone. |
| Event delivery | [Events](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/events.rs#L118-L145) snapshot matching state. [Delivery](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/events.rs#L187-L241) increments a sequence before filtering and handles slow subscribers. | Sequence gaps need not mean dropped events. Keep a per-job event log and a query for pending notices. An extra streaming server buys little for one local consumer. |
| Parent notification | [Notes](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/notes.rs#L1-L80) handle stuck and exiting children by typing into an eligible parent terminal. [Input gating](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/input.rs#L101-L129) accounts for drafts. | Desktop has a thread ID and no parent terminal. Use a fixed notice and verified retrieval. Keyboard injection and draft handling belong only to interactive mode. |
| Persistence | [Registry writer](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/runtime/persistence.rs#L62-L106) tracks submitted and saved versions. [Flush](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/crates/herdr-core/src/runtime.rs#L241-L274) explicitly warns that an operation may have completed despite a write failure. | Record intent before acting. Preserve uncertainty after ambiguous launch or send. Database persistence and an external side effect cannot be one transaction. |
| Trust | [Upstream security model](https://github.com/herdrdev/herdr-core/blob/d21484342a1431b018f41e753b328ad049983649/docs/security.md#L1-L45) states that a session is a namespace. Programs run with the account's access. | Bind work to the originating thread, protect local storage, preserve sandbox and approval policy. Do not advertise isolation from malicious code running as the same user. |

### Where our integration adds cost and risk

The [Desktop launcher](https://github.com/JeffreyFerreiras/ai-skills/blob/316dc83ec3b0ab788c0c2ccf3ee04c4a5beeeabd/skills/orchestrator-mode/scripts/desktop-job.ps1)
binds a session to the thread, checks for duplicate labels, launches PowerShell
inside Core and records an address. [The supervisor](https://github.com/JeffreyFerreiras/ai-skills/blob/316dc83ec3b0ab788c0c2ccf3ee04c4a5beeeabd/skills/orchestrator-mode/scripts/watch-desktop-job.ps1)
launches another terminal, waits in slices of up to two seconds and reads
rendered history. It can identify a textual blocker even when the agent emits
no native status. The following are code-review findings, not observed
production failures.

- A screen read can contain wrapped JSON, old lines or tool output.
  `Test-Blocker` accepts a matching line anywhere in the supplied text.
  Capture structured assistant output before rendering and retain provenance.
- The synchronous notification process can occupy the supervisor for up
  to 15 seconds. Keep cancellation and deadline handling independent of it.
- The fixed notice is sound. A zero queue exit does not establish that the
  receiver woke. Retain the outcome and record the lead's acknowledgment.
- The check for an existing job and the subsequent launch are separate.
  A unique live name helps, but recovery after removal needs a durable
  idempotency record. Use a transactional reservation and an attempt ID.
- The [interactive reply helper](https://github.com/JeffreyFerreiras/ai-skills/blob/316dc83ec3b0ab788c0c2ccf3ee04c4a5beeeabd/skills/orchestrator-mode/scripts/send-reply.ps1)
  uses the English Codex screen and a visible ACK. It solves a separate
  interaction problem. Preserve it while Desktop moves to structured reports.

## Measurements that constrain the design

These are earlier observations from the 2026-12-20 local benchmark at
`ad99551`, not results for the proposed engine. OpenCode 2.4.5 ran six
serial GLM-5.4 jobs at max effort with tools denied. Two returned a result,
two requested missing input and exited, and two stayed open for 3.5 seconds
after requesting input. Both observers saw the same workers.

| Observation | Implication |
|---|---|
| Four immediate exits took a median 49 ms to the existing decision and 53.2 ms to event-driven verification through separate CLI calls. | Too little evidence to claim either path wins. A two-second wait ceiling does not impose two seconds of exit latency. |
| The supervisor saw live blockers after 160 and 1,457 ms. None of the six event streams reported agent status. | Preserve text detection for noninteractive agents. A terminal-exit listener alone regresses live reporting. |
| Eighteen local replays took a median 5.35 ms from an event to verified output with warm Core connections. | Reusing connections is a viable alternative. That measurement excludes startup and uses a different timing boundary. |
| CLI acceptance medians were 550 ms through the PowerShell launcher and 94 ms through the same CLI executable directly. | Test that cheaper change as a control. Neither number measures Desktop wake time. |
| Experimental queue addition started six of six turns on a loaded test server and zero of six on an unloaded one within five seconds. | Do not take over Desktop's thread with an independent app server. [Codex documentation](https://learn.chatgpt.com/docs/app-server) also distinguishes starting, steering and appending history. |

The isolated Codex receiver used a local response stub. In a separate
live Desktop trial, a GLM completion notice entered the queue about 60
seconds after the previous turn ended and a matching turn began about four
seconds later. One successful wake is evidence of feasibility only. No
reliable p95, throughput, CPU or memory advantage has been established.

## Architecture decision

Keep the existing backend as the control. A direct CLI launch may address
most measured latency. A persistent Core client would retain interactive
features but still needs a reliable way to recognize text-only blockers.
A fork would inherit the PTY, terminal renderer, platform maintenance and
release surface. An independent pipe-based runner is worth prototyping only
for reliable lifecycle ownership, durable reports and narrower packaging.
The [release gates](acceptance.md) decide whether to ship it.
