# Windows orchestration acceptance results

**2026-12-20 · Keep Herdr in production. Continue the Rust prototype.**

The [acceptance contract](acceptance.md) requires A01 through A14 and the
A15 performance thresholds together. Faster execution cannot offset a false
success, overlapping writes or a misdirected report. This run did not change
the engine, deploy a router or modify an installed skill.

## Scorecard

A fail means a requirement was contradicted. Pending means the proof is
incomplete. A passing characterization test can expose a failed release gate.

| Gate | Status | Evidence and remaining work |
|---|---|---|
| A01 Portability | Fail | [Relocation](tests/compat.ps1) passed under a Unicode path with restricted and normal PATH. Binary imports were Windows libraries only. A missing worker returned generic `invalid request`. Acknowledgment left the journal. No clean Windows account or packaged notice bundle was available. |
| A02 Admission | Fail | [Admission](tests/admission.rs) rejected nine invalid packets with zero starts, five at schema validation. An altered executable ran without proof of workspace, permissions or billing. The [flows](tests/flows.rs) verified argument handling. |
| A03 Replay | Fail | Sixteen callers launched one worker. One caller succeeded and 15 failed. After discarding the receipt, `receive` recovered the job. Both identical and changed retries returned the same error. No post-removal deduplication record exists. |
| A04 Concurrency | Fail | Four independent workers overlapped. Conflicting writers and simulated Go callers also overlapped. One cancellation left seven completions intact. Foreign reads and mutations were denied or empty. No supplied concurrency limit. |
| A05 Output | Fail | [Stream fixtures](tests/signals.rs) covered fragmented UTF-8, tool output, bad JSON, provider errors, incomplete streams and nonzero exit. No explicit completeness field. Direct parser probes accepted text following a stop event as complete and recognized a user-role text event as a blocker. |
| A06 Blocker lifecycle | Pass | One committed live notice before release, no repeat for the same blocker, a separate completion after resumption, one immediate blocked outcome, silent timeout and no input. Only one blocked event per job is representable. Multiple distinct questions remain a design limitation. |
| A07 Containment | Fail | [Faults](tests/faults.rs), [boundary probes](tests/boundaries.rs) and [supervisor crashes](tests/crash.rs) exercised failed reservation, invalid executable, suspended worker, parent loss, stderr flood, hung callback and isolated control. A repeated cancel before resume succeeded. Cancellation after settlement returned an error. Failure to prove settlement produced unknown. OS API faults inside process setup were not exhaustively injected. |
| A08 Deadline | Fail | A one-hour backward clock shift did not extend the 300 ms test budget. Forward shift triggered early timeout. Late success after a forced delay remained evidence only. These probes used a private clock and the actual supervisor source. A delayed, contended dispatch killed a flooding tree 16 ms after the original two-second deadline with the queue hung. An injected 503 returned generic provider error. An expired fresh ID was rejected when the caller carried the deadline. No cross-attempt budget or approval enforcement. |
| A09 Durability | Fail | Recovery preserved committed outcomes and acknowledgments, exposed interrupted work as unknown and prevented blind resend. SQLite full during notice insertion rolled back the outcome. A damaged database header failed closed. Two readers saw the same pending event. With write access to the private test journal, changing the job state exposed a false success alongside a failed notice. Changing its owner exposed the result to another thread. |
| A10 Bounds | Fail | The fixtures drained over-limit lines and streams. Hostile text did not change the fixed notice or run commands. A diagnostic canary stayed out of the journal. The reason combines overflow and pipe error. Per-job limits do not bound retained history. |
| A11 Delivery states | Fail | A resume warning did not trigger a resend. Timeout and a known pre-send launch failure both resulted in uncertain delivery, with different diagnostic categories. Duplicate retrieval and acknowledgment were harmless. |
| A12 Removal | Fail | Two removal attempts returned `unsupported operation`. Acknowledgment retained the payload. The tests preserved unrelated files. Path redirects, tombstones, and cleanup after removal cannot be certified. |
| A13 Compatibility | Pending | Seven native agents returned through native delivery. [Interactive test](tests/interactive.ps1) exercised real attach, steering, reply acknowledgment and duplicate suppression with a simulated lead. Manual Herdr → Rust → Herdr routing let the original jobs drain. No deployed router or genuine interactive Codex lead was exercised. |
| A14 Desktop | Pass | Both the [original live pair](benchmark.md) and the reverse pair delivered in the originating chat. The disconnected CLI left a retrievable report and an uncertain delivery status. |
| A15 Measurement | Pending | The Rust latency, outcome and resource targets passed. Internal timestamps remain incomplete. See the controlled comparison below. |

## Controlled measurements

The [450 trials](evidence/acceptance.jsonl) all produced exactly one accepted local notice and ended with zero active descendants. All 90 held notices arrived before the worker exit marker. The 60 mismatches were all Herdr flood trials. Herdr reported a normal exit despite output beyond the Rust limit. This tests a fail-closed policy, not loss of a notification.

Compared with direct-launcher Herdr, Rust saved **3,187.5 ms of median CPU per job (97.1%)** and **271.4 MiB of median peak working set (91.5%)**. The highest sampled peaks were 32.9 versus 314.6 MiB, a 281.7 MiB reduction (89.5%). The investment threshold was 25% in either resource with at most 10% regression in the other. The median time from the normal exit marker to receiver entry fell from 396.2 ms to 111.9 ms with only the launcher change, then to 35.9 ms with Rust. The direct Herdr control had a slower cold launch than the shim in this run. Neither change measures model speed.

Rust p95 to observable commit was 19.9 ms for blockers (limit 250) and 26.6 ms for completion (limit 100). All 30 silent worker trees were gone within 17.5 ms after deadline, bounding termination start below 250 ms and exit below two seconds. In all 300 Herdr trials the sampler saw the Core and holder PIDs. Three working-set reads missed short-lived processes. The largest sampling gap was 34.9 ms.

**Median / nearest-rank p95** from the [scorecard](examples/scorecard.rs). Matched counts require the expected event, one local receipt and no remaining process. Cancellation expects a failure on Herdr. Mixed-case intervals with different origins are omitted.

| Path | Case | Matched | Launch ms | Commit ms | Receiver ms | Tree exit ms | CPU ms | Peak MiB | Processes | Retained KiB | Total ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rust | done | 30/30 | 49.8/58.5 | 10.9/26.6 | 35.9/46.8 | — | 62.5/93.8 | 19.4/19.9 | 5.0/5.0 | 20.0/20.0 | 99.8/113.1 |
| rust | hold | 30/30 | 52.7/63.3 | 10.8/19.9 | 28.4/35.7 | — | 78.1/125.0 | 32.4/32.9 | 5.0/5.0 | 20.0/20.0 | 3567.5/3581.3 |
| rust | silent | 30/30 | 69.4/93.8 | 24.4/43.6 | 43.7/56.3 | 9.0/17.0 | 101.6/140.6 | 25.1/25.2 | 6.0/6.0 | 20.0/20.0 | 3559.3/3578.8 |
| rust | cancel | 30/30 | 63.1/81.7 | 55.1/68.8 | 72.7/89.7 | 42.9/56.3 | 93.8/125.0 | 30.8/31.2 | 7.0/7.0 | 20.0/20.0 | 173.3/195.9 |
| rust | flood | 30/30 | 52.2/61.1 | 14.1/29.7 | 35.9/53.9 | — | 109.4/156.2 | 19.8/20.1 | 5.0/5.0 | 20.0/20.0 | 136.1/166.7 |
| rust | all | 150/150 | 57.5/76.5 | — | — | — | 93.8/140.6 | 25.1/32.7 | 5.0/7.0 | 20.0/20.0 | 173.3/3575.8 |
| herdr-direct | done | 30/30 | 1404.7/1591.8 | — | 111.9/133.5 | — | 2945.3/3484.4 | 283.4/286.5 | 56.0/56.0 | 6.1/6.1 | 2412.2/2702.3 |
| herdr-direct | hold | 30/30 | 1403.7/1680.1 | — | 105.1/120.8 | — | 3343.8/4375.0 | 293.9/296.9 | 62.0/62.0 | 6.2/6.2 | 5801.8/6386.0 |
| herdr-direct | silent | 30/30 | 1431.3/1974.7 | — | 439.5/1129.3 | 366.1/1054.1 | 3484.4/4671.9 | 297.6/301.5 | 61.0/64.0 | 6.1/6.1 | 4865.8/5753.1 |
| herdr-direct | cancel | 30/30 | 1430.6/1803.2 | — | 120.8/136.3 | 36.5/45.3 | 2945.3/3343.8 | 297.7/299.2 | 63.0/63.0 | 6.0/6.1 | 2451.2/3026.2 |
| herdr-direct | flood | 0/30 | 1423.1/1610.6 | — | 123.2/144.0 | — | 3937.5/4515.6 | 310.7/314.3 | 59.0/59.0 | 581.3/581.3 | 2742.6/2987.7 |
| herdr-direct | all | 120/150 | 1418.8/1803.2 | — | — | — | 3281.2/4375.0 | 296.5/312.9 | 61.0/64.0 | 6.1/581.3 | 2772.1/5946.5 |
| herdr | done | 30/30 | 1223.1/1399.4 | — | 396.2/489.7 | — | 3164.1/3625.0 | 346.7/349.2 | 57.0/57.0 | 6.1/6.1 | 2505.7/2841.4 |
| herdr | hold | 30/30 | 1278.9/1690.4 | — | 394.9/482.6 | — | 3726.6/4515.6 | 361.3/365.0 | 63.0/63.0 | 6.2/6.2 | 5713.9/6215.2 |
| herdr | silent | 30/30 | 1225.5/1585.8 | — | 1200.3/1461.3 | 843.9/1056.7 | 3609.4/4843.8 | 349.9/353.0 | 65.0/65.0 | 6.1/6.1 | 5529.8/5929.2 |
| herdr | cancel | 30/30 | 1243.6/1566.7 | — | 430.3/507.7 | 35.4/43.8 | 3648.4/4375.0 | 353.4/356.5 | 64.0/64.0 | 6.0/6.1 | 2640.1/3165.5 |
| herdr | flood | 0/30 | 1201.4/1489.7 | — | 410.0/511.7 | — | 3906.2/5015.6 | 366.7/371.9 | 60.0/60.0 | 581.3/581.3 | 2820.3/3412.1 |
| herdr | all | 120/150 | 1233.4/1566.7 | — | — | — | 3609.4/4640.6 | 353.5/369.4 | 63.0/65.0 | 6.1/581.3 | 2901.0/5929.2 |

For the [warm completion trials](evidence/warm.jsonl), each path had one priming job followed by 30 measured jobs. All 93 returned one notice. A shared shell and a running Core narrowed the launch gap.

| Path | Worker entry ms | Exit marker to receiver ms |
|---|---:|---:|
| rust | 55.2/73.1 | 47.7/57.3 |
| herdr-direct | 902.3/1038.3 | 151.5/197.9 |
| herdr | 895.4/1068.9 | 507.3/657.7 |

### Measurement boundaries

- [Rust driver](examples/acceptance/main.rs), [Herdr control](examples/acceptance/herdr.rs) and [meter](examples/acceptance/meter.rs) ran one trial at a time. Each round rotated three paths through five deterministic cases. The same Rust executable acted as worker and local queue recorder. Both direct paths used a native recorder. The other Herdr path wrapped the recorder with a PowerShell script. This isolates launcher overhead without sending hundreds of messages to a real chat.
- Fresh launches included a new state directory, a new Rust supervisor or a PowerShell process and private Core server. The OS cache was not flushed. The separate [warm test](tests/warm.ps1) keeps one PowerShell caller, Core session and Rust journal across completions. Real inference was excluded from these measurements. The workstation remained in ordinary use.
- Launch runs from immediately before the backend invocation to worker entry. For timeout and cancellation the worker first spawned its child. Callback delay begins just before a normal worker exits, immediately before blocker or final flood text, at cancellation request or at the 3,500 ms silent deadline. The receiver records entry and a final marker before returning. The return marker excludes final process teardown. Herdr cancellation used an identity-checked worker kill and produced `failed`. Rust used `cancel`. The held blocker stayed open for 3,500 ms. The flood used 1,152 JSON progress lines with 8,000 padding bytes each and a valid final answer.
- QueryPerformanceCounter measured local intervals. The first visible SQLite notice, sampled by a separate read-only connection about every 2 ms, bounds commit latency from above. A Herdr event timestamp precedes queue invocation and does not establish durable commit. The traces retain UTC millisecond decisions and, for Rust, queue claims. Internal first-byte receipt and exact queue process return were not separately instrumented. Tree exit uses handles to both fixture processes and bounds termination start from above. Wall-clock deadlines have millisecond precision.
- Windows Job Object CPU includes terminated descendants, subtracting the driver. Working sets sum sampled descendants every 5 ms. Shared pages count per process. Brief peaks can be missed. Process counts include helper processes. Retained bytes cover the Rust SQLite file or Herdr state directory before cleanup, excluding binaries, fixtures and profiles. Total elapsed includes Herdr retrieval, removal and server stop. Rust has no equivalent removal and returns the report inline. Absolute numbers describe these workflows on this machine.

## Provider and Desktop evidence

[Six new GLM-5.4 jobs](evidence/glm-series.jsonl) ran serially through OpenCode 2.4.5, `opencode-go/glm-5.4#max`, standalone build agent, all tools denied. The Go API confirmed all three allowances were available. The user confirmed balance fallback was off. The [live driver](examples/benchmark.rs) alternated Rust and Herdr. For 144–149 items, both explicit-capacity tasks returned `BOXES-12`. Four tasks omitted capacity and asked for it. Both held blockers reached the local recorder before exit. Worker time including CLI startup and response validation ranged from 3.506 to 6.169 seconds.

[Replays](evidence/replay.jsonl) used each captured first line identically in all three paths with a normalized stream. All 18 matched. Median delay to the local receiver was 36.6 ms for Rust, 114.9 ms for direct Herdr and 421.4 ms for the shim. Six samples cannot establish provider tail latency or speed of a real chat wake.

The [disconnected probe](examples/disconnected.rs) used the real Codex 0.174.0 CLI, a random nonexistent thread, an empty profile and a local worker. The report stayed retrievable as `BOXES-12`, with one pending event marked `uncertain` and a diagnostic. Six processes were accounted for and zero remained at return. This does not prove an existing signed-in Desktop conversation survives every kind of transport outage.

The prior busy blocker and idle completion were rechecked against the originating thread and acknowledged journal records. Both commands recorded a resume warning despite successful delivery. The prior idle queue claim was 59.302 seconds after the preceding turn ended. The matching turn began about 2.7 seconds later. Desktop turn timestamps have one-second resolution.

The reverse pair used two serial GLM-5.4 jobs at max effort with the real Codex queue. The busy completion settled at 16:40:10.065 UTC and claimed the queue at 16:40:10.068 UTC. The CLI accepted the message with a resume warning. The previous turn ended and the matching turn started at 16:40:43 UTC. The verified report returned `BAGS-16` and was acknowledged once.

That turn ended at 16:41:01 UTC. The delayed blocker claimed the queue at 16:42:05.030 UTC, about 64 seconds into idle time. The CLI accepted it with a resume warning. The matching turn began at 16:42:12 UTC, about seven seconds later. There was no intervening input or scheduled wake. The launch receipt, fixed notice and retrieved event matched the same thread, job and blocked outcome. GLM requested the missing capacity per bag for 241 marbles. This was the only pending job. One acknowledgment cleared the list. These four observations demonstrate delivery in the tested cases without establishing a reliability guarantee.

## Reproduction

[Build and license inventory](evidence/acceptance-manifest.txt) includes the working tree fingerprints. The Rust package was untracked. The repository commit alone cannot reconstruct this build. Herdr ships [notices](https://github.com/JeffreyFerreiras/ai-skills/blob/edb851131e717f72e1d41d55fe6b5f73e0b694d9/skills/orchestrator-mode/bin/windows-x64/THIRD-PARTY-NOTICES/herdr-core.txt). Cargo license metadata is an inventory, not a complete distribution package.

From `core/orchestration` in PowerShell 7 on Windows x64, use fresh output names.

```powershell
cargo fmt --check
cargo clippy --offline --locked --all-targets -- -D warnings
cargo test --release --locked --offline
cargo test --release --locked --offline --example scorecard
cargo build --release --locked --offline --bin orchestrator --examples
./target/release/examples/acceptance.exe suite 1 30 target/full.jsonl
./target/release/examples/scorecard.exe target/full.jsonl
pwsh -NoProfile -NonInteractive -File tests/warm.ps1 -Rounds 30 > target/warm.jsonl
pwsh -NoProfile -NonInteractive -File tests/replay.ps1 -File evidence/glm-series.jsonl > target/replay.jsonl
$cli=(Resolve-Path "$env:APPDATA/npm/node_modules/@openai/codex/node_modules/@openai/codex-win32-x64/vendor/x86_64-pc-windows-msvc/bin/codex.exe").Path
./target/release/examples/disconnected.exe $cli
```

For **new live captures only**, verify authorization and included billing
before each call. Use the approved OpenCode executable. Each command
runs one real task. Stop if a call fails.

```powershell
$oc=(Resolve-Path "$env:APPDATA/npm/node_modules/@opencode/cli/bin/opencode.exe").Path
foreach ($trial in 1..6) {
    ./target/release/examples/benchmark.exe --live-one $oc $trial
    if ($LASTEXITCODE) { throw "Trial $trial failed" }
}
```

From the repository root, run the compatibility checks and validators.

```powershell
pwsh -NoProfile -NonInteractive -File core/orchestration/tests/compat.ps1
pwsh -NoProfile -NonInteractive -File core/orchestration/tests/interactive.ps1
pwsh -NoProfile -NonInteractive -File skills/orchestrator-mode/tests/test-portability.ps1
pwsh -NoProfile -NonInteractive -File skills/orchestrator-mode/tests/test-desktop-job.ps1
python -B skills/skill-doctor/scripts/skill_doctor.py .
python -B scripts/build-docs.py --check
```

[Test output](evidence/acceptance-tests.txt) includes 11 passing unit tests and six successful process suites. Release failures printed by probes are intentional observations. The statistics test, formatting and strict Clippy checks passed after fixing a test iterator warning. The rollback fixture initially attempted cleanup before its blocked worker settled. The corrected test explicitly waits for settlement. Both compatibility scripts then passed. The repository validators and direct package link check were run separately.

```powershell
python -B -c "import runpy, pathlib; m=runpy.run_path('scripts/build-docs.py'); root=pathlib.Path.cwd(); errors=m['check_links'](root,list((root/'core/orchestration').glob('*.md'))); print(errors); raise SystemExit(bool(errors))"
```
