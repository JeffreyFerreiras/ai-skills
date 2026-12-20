# GLM-5.4 prototype benchmark

**2026-12-20 · Windows x64 · Engineering sample, no cutover**

The Rust prototype launched the worker and reported its result faster on
this machine. The experiment does not establish faster model inference,
faster wake of a real Desktop conversation, or lower resource consumption.

## Six live jobs

OpenCode 2.4.5 ran `opencode-go/glm-5.4#max` serially with a private
server and tool permissions denied. Each backend got one completion, one
missing-input reply and one missing-input reply held open for 3.5 seconds.
Both detected the held blocker before process exit. All six measured jobs
produced exactly one correctly classified notice in the local receiver.

| Backend | Median cold launch | Median worker time | Median reply to local receiver | Held blocker to decision |
| --- | ---: | ---: | ---: | ---: |
| Rust prototype | 48 ms | 4,379 ms | 30 ms | <1 ms on the recorded clock |
| Herdr Core 0.1.23 and current scripts | 1,297 ms | 4,166 ms | 402 ms | 1,488 ms |

[Six raw measurements](evidence/live.jsonl). Small samples are sensitive
to worker startup, machine load, provider variance and polling phase. A
recorded zero means both timestamps landed in the same millisecond.

The first two calibration launches stopped on a reporting assertion.
The first did not retain a diagnostic. The second received the correct
first line and an extra explanation. The benchmark now checks the first
line, successful provider exit, session, final stop event and absence of
tool and error events. Those attempts are excluded from the six timed
jobs. A separate direct OpenCode call through the engine returned `51`
for 17 × 3. A Codex CLI call returned `PROTOTYPE-OK` with
`gpt-6.2-sol` at high effort. Neither smoke test contributes to the table.

## Direct-executable control

The first live run used a release build linked to the Visual C++ runtime.
The final portable build statically links the CRT. The following offline
measurements used that build with deterministic outputs. The CLI control
replaced only Herdr's PowerShell queue shim with the same native recorder
used by the Rust engine. Herdr still used its PowerShell launcher and
watcher. No model calls were required for these 27 runs.

| Backend | Trials | Cold launch median | Reply to receiver median | Range |
| --- | ---: | ---: | ---: | ---: |
| Herdr with PowerShell receiver | 9 | 1,261 ms | 388 ms | 379–735 ms |
| Herdr with direct receiver | 9 | 1,276 ms | 102 ms | 93–118 ms |
| Rust with direct receiver | 9 | 46 ms | 35 ms | 26–41 ms |

[Offline samples](evidence/static-controls.jsonl). Each path ran all
three scenarios three times with rotating order. All nine held-blocker
trials were detected before exit. The difference in median receipt times
between the two Herdr paths was 286 ms. The difference between the two
direct paths was 67 ms. This compares complete workflows, including their
different startup costs. It does not isolate Rust from PowerShell, terminal
emulation or SQLite. Some samples overlapped local build and test work.

## How to repeat

Use [the build instructions](prototype.md) from this package directory.
The [Rust driver](examples/benchmark.rs) requires the repository's
[Herdr baseline](https://github.com/JeffreyFerreiras/ai-skills/tree/edb851131e717f72e1d41d55fe6b5f73e0b694d9/skills/orchestrator-mode/) and PowerShell 7 on the
comparison machine. The shipped prototype itself uses neither.

```powershell
cargo build --release --locked --bins --examples
./target/release/examples/benchmark.exe --fixture 3
```

The next command makes six real calls. Verify the route, billing and
authorization before running it. The output is one JSON line per trial.

```powershell
$oc = (Resolve-Path "$env:APPDATA/npm/node_modules/@opencode/cli/bin/opencode.exe").Path
./target/release/examples/benchmark.exe --live $oc
```

The driver creates isolated sessions and work directories. It passes the
same command form through each transport. Its worker runs the real CLI
for live trials and emits a normalized, compact event stream so terminal
line wrapping does not change the comparison. The timer begins before
starting each launcher. `launch_ms` ends at entry to the measurement
worker. `work_ms` includes model execution and response validation.
`decision_ms` and `receipt_ms` start just before the validated text is
emitted. The former ends at the supervisor's event timestamp, the latter
when the private recorder sees the fixed notice. A held worker sleeps
after emitting text. The synthetic queue never calls Codex. The timestamps
use the local UTC clock with millisecond resolution. No live billing
secrets, conversation IDs or worker sessions are stored in these samples.

## Release gates

The [acceptance criteria](acceptance.md) remain the release contract.
This is the first slice. No complete release gate is claimed.

| IDs | Evidence in this prototype | Still required |
| --- | --- | --- |
| A01, A13 | Relocated executable ran under a Unicode path with restricted PATH. Static build imported only Windows DLLs. Existing skill untouched. | Clean machine, packaging provenance, production routing and rollback during a live job. |
| A02–A04 | Job uniqueness, argument round trip, thread checks, explicit pins and denied tool use in trials. | Trusted authorization, billing and workspace admission, race tests, serial Go enforcement and idempotent recovery. |
| A05–A08 | Completion, blockers, missing or malformed output, provider failure, oversized output, cancellation and timeout including a descendant. | Full event and retry matrix, crash injection, clock changes and contention. |
| A09–A12 | Transactional notices, thread-scoped reads, bounded capture, fixed notices, recovery on lost supervisors and interrupted sends. See [recovery tests](tests/crash.rs). | Read leases, remaining crash boundaries, storage failure, redaction, retention, removal and state-directory protection. |
| A14 | Live Rust blocker while busy and completion while idle, both verified in the originating Desktop chat. | Exercise the reverse pairing and a disconnected receiver before release. |
| A15 | Six live jobs and 27 offline controls, with latency samples. | 30 repetitions per scenario, p95, cold and warm tests, full process-tree CPU and peak working set, release comparison under controlled load. |

## Follow-up verification, 2026-12-20

Two serial OpenCode GLM-5.4 jobs at max effort used the Rust supervisor
and the actual Codex CLI queue. The first requested missing bag capacity
while Desktop was busy. Its notice started a turn when the previous one
ended. The second ran through the delayed probe and returned `BAGS-16`
for 241 marbles at 16 per bag. Fifteen bags would hold only 240.

The previous turn ended at 15:30:40 UTC. Rust recorded the completion
queue claim at 15:31:39.302 UTC. The matching notice started a new turn
at 15:31:42 UTC, before the scheduled backstop. Turn timestamps have
one-second resolution. Both jobs exited successfully before their
deadlines. Both queue commands returned zero with a resume warning.
The lead verified each thread and job binding and acknowledged both
events. The pending list was empty afterward. This is one observed idle
wake, not a delivery guarantee.

The figures above predate the additional adapters and recovery changes.
The updated build passed 11 Rust unit tests and both standalone process
suites. [The crash suite](tests/crash.rs) terminated its own supervisors
while a worker and descendant were active and while a synthetic queue
receiver was running. Recovery preserved the completed report, left
interrupted execution unknown and marked an interrupted send uncertain.
It preserved an acknowledgment that raced with queue termination. Repeated
recovery produced no duplicate worker or send. A foreign thread could not
reconcile the job.

The [flow suite](tests/flows.rs) uses synthetic processes for all four
adapters and checks that a resume warning is retained without persisting
raw diagnostics. Two additional checks used temporary vendor packages
outside the skill. Neither used a paid Cursor or Claude model.

- Cursor Agent for Windows, build `2026.12.15-99da7c2`, matched the
  [vendor checksum](https://downloads.cursor.com/lab/2026.12.15-99da7c2/windows/x64/agent-cli-package.zip.sha256).
  The real Node entrypoint accepted the headless arguments. The isolated
  profile had no credentials. The engine returned `failed` with
  `authentication required`. Successful provider delivery remains unverified.
- Claude Code `2.1.353` for Windows x64 matched the npm registry SHA-512.
  With temporary settings, a synthetic API key and a loopback HTTP provider,
  the real CLI emitted init, assistant and completion events. The Rust
  adapter recorded `CLAUDE-LOCAL-OK`. This verifies CLI integration with a
  simulated model response. The init event omitted effective effort.
