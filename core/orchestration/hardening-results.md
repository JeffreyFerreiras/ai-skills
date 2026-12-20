# Hardened orchestration acceptance

**Windows x64 · 2026-12-20 · Local prototype, no cutover**

The [prior run](acceptance-results.md) found eleven failing release gates.
The [new tests](evidence/hardened-tests.txt) exercise the corrected behavior.
The remaining evidence gaps prevent a production switch. The installed skill
still uses Herdr.

## Gate decisions

The [original criteria](acceptance.md) govern these results. A pass applies to
the stated scenarios and trust boundary. Pending means a required check
could not be established here.

| ID | Decision | Observation |
|---|---|---|
| A01 | Pending | The [packaged executable](packaging/README.md) ran from a relocated Unicode directory with restricted and normal PATH. Missing worker and queue executables now produce specific errors before launch. Two builds produced identical ZIP hashes, and archive verification passed. The test used this development account. No clean Windows test account or VM was available. |
| A02 | Pass | [Admission tests](tests/admission.rs) rejected ten invalid inputs with no starts. Separate checks covered a missing grant, replaced binary and prompt substitution. The trusted lead pins the executable, requested model, effort, tool restrictions, workspace, thread and billing decision. The engine cannot independently audit the provider account. |
| A03 | Pass | All 16 simultaneous submitters got the same reservation for one worker. Identical replay after loss of the first receipt succeeded. Changed requests and removed IDs were rejected. |
| A04 | Pass | Four independent workers overlapped. The supplied caps, write conflict and shared Go controls rejected excess work across threads. Settlement released its slot. Another thread could not read or cancel the job. All participating leads must share one journal. |
| A05 | Pass | [Signal tests](tests/signals.rs) exercised fragmented UTF-8, role and message identity, incomplete and contradictory streams, provider failures and exit codes. The previous false blocker and post-stop cases now fail closed. |
| A06 | Pass | A durable live blocker preceded exit. Repeated text did not notify twice. Resumption produced a distinct completion. Claiming the pending blocker returned its earlier snapshot. A silent worker timed out without input. |
| A07 | Pass | [Launch probes](tests/boundaries.rs) injected faults at tree creation, suspended execution, resume, post-resume and lost settlement proof. Repeated cancellation worked before and after settlement. [Crash fixtures](tests/crash.rs) verified worker and descendant exit while an independent control survived. Internal Windows API failure combinations were not individually simulated. |
| A08 | Pass | Dispatch, preflight, contention and a linked retry shared an absolute deadline and a monotonic ceiling. An injected backward clock jump did not extend the budget. A forward jump expired work early. A late exit stayed timed out. Only a settled retryable 503 with fresh approval and no-effects confirmation permitted a linked retry. These tests used shortened deadlines. |
| A09 | Pass | [Journal tests](tests/faults.rs) rejected forged success, owner substitution, corruption and tampered retry history. SQLite full rolled back a partial commit. Racing consumers got one claim. Repeat acknowledgment retained the timestamp. Crash recovery preserved known outcomes and left uncertain sends unsent on recovery. The full-disk test injected SQLite's real full error without filling the host volume. |
| A10 | Pass | Over-limit output drained with explicit truncation. Fixed notification arguments excluded hostile output. Diagnostic canaries stayed out of the journal. A 256 MiB main database limit bounds retained records. Logs, temporary files and provider profiles are separate. |
| A11 | Pass | Launch failure before send produced `not-sent`. An ambiguous failure or timeout produced `uncertain`. A resume warning preserved acceptance. Duplicate retrieval and acknowledgment did not resend. |
| A12 | Pass | Verified removal cleared a settled, acknowledged payload and kept a deduplication record. A second removal was harmless. Live, foreign, unacknowledged, unknown and uncertain jobs, altered identities, a junction and a hardlink were refused. Unrelated files survived. This is logical removal. |
| A13 | Pending | Native agents returned through host delivery. [Interactive Herdr](tests/interactive.ps1) passed real attachment, steering, acknowledgment and duplicate suppression with a simulated lead. [Manual rollback](tests/compat.ps1) launched another Herdr job while the original Herdr and Rust jobs were still active and let all three drain. No production router was installed or switched. |
| A14 | Pass | All four live GLM-5.4 callbacks matched the originating thread, job and event. Both busy notices reached the next turn. Both idle notices woke the chat. The disconnected CLI retained the report and exposed uncertainty. |
| A15 | Pass | All 150 Rust outcomes matched. Latency and both resource measures cleared the thresholds. See the full distribution below. |

## Measurements

Against direct-launcher Herdr, Rust saved **3,234.4 ms of median process-tree CPU per trial (96.7%)**. The largest combined working set fell from 316.4 to 33.4 MiB, a reduction of **283.0 MiB (89.5%)**. Median trial peaks were 299.8 and 25.6 MiB respectively. These clear the 25% threshold with no regression in the other resource.

Median fresh launch was 69.2 ms for Rust, 1,274.6 ms for Herdr and 1,437.9 ms for the direct control. The [first prototype](acceptance-results.md) measured 57.5 ms and 93.8 ms median CPU, versus 69.2 ms and 109.4 ms now. The two runs used different host conditions and instrumentation. The numbers cannot attribute the entire difference to hardening.

Rust p95 was **5.5 ms** to commit a held blocker (limit 250) and **23.0 ms** to commit a normal result (limit 100). The latest termination start was 4.4 ms past the silent deadline. All 30 silent worker trees exited within 5.6 ms. Three start offsets were between −0.71 and 0 ms, within the UTC deadline's millisecond resolution. The maximum cancellation shutdown was 78.3 ms. Cancellation was slower on Rust than either Herdr kill control.

Every trial produced one accepted local notice with zero remaining descendants. All 90 held callbacks preceded the exit marker. The other 60 outcomes that differed from the fail-closed policy were Herdr flood trials. Both Herdr paths reported success after a zero exit. Rust reported truncation on every flood. Cancellation used a verified kill on Herdr (reported failed) and explicit cancellation on Rust. The sampler observed both Herdr processes in all 300 controls, skipped seven transient working-set reads, and had a maximum sample gap of 13.1 ms.

### Timing and resource boundaries

[Raw samples](evidence/hardened.jsonl) cover 30 rounds of five cases across
three paths with rotating order. The [driver](examples/acceptance/main.rs)
requires one matching notice, the correct terminal report, verified test
identities and no remaining process. The [local check](examples/scorecard.rs)
rejects missing measurements. It compares median CPU and the largest
sampled combined working set on the complete mix. All failures remain in
the denominator. Table entries are median / nearest-rank p95.

| Path | Case | Matched | Launch ms | Commit ms | Receiver ms | Tree exit ms | CPU ms | Peak MiB | Processes | Retained KiB | Total ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rust | done | 30/30 | 64.7/77.5 | 11.4/23.0 | 37.5/47.0 | — | 93.8/125.0 | 20.5/20.9 | 5.0/5.0 | 28.0/28.0 | 119.1/136.6 |
| rust | hold | 30/30 | 63.5/110.4 | 3.9/5.5 | 29.4/40.2 | — | 125.0/187.5 | 32.6/33.3 | 5.0/5.0 | 28.0/28.0 | 3580.1/3630.0 |
| rust | silent | 30/30 | 75.1/90.6 | 7.2/20.6 | 32.6/47.8 | 2.9/5.5 | 109.4/203.1 | 25.6/25.8 | 6.0/6.0 | 28.0/28.0 | 3546.3/3560.7 |
| rust | cancel | 30/30 | 75.8/92.8 | 58.1/80.7 | 82.7/103.0 | 54.5/77.8 | 109.4/156.2 | 32.9/33.4 | 7.0/7.0 | 28.0/28.0 | 195.6/218.6 |
| rust | flood | 30/30 | 60.3/91.9 | 12.1/13.4 | 36.7/43.2 | — | 125.0/187.5 | 20.6/21.1 | 5.0/5.0 | 28.0/28.0 | 143.2/180.8 |
| rust | all | 150/150 | 69.2/91.9 | — | — | — | 109.4/187.5 | 25.6/33.0 | 5.0/7.0 | 28.0/28.0 | 198.4/3593.4 |
| herdr-direct | done | 30/30 | 1452.6/1667.4 | — | 114.2/132.8 | — | 3156.2/3687.5 | 286.6/289.9 | 56.0/56.0 | 6.1/6.2 | 2416.1/2809.5 |
| herdr-direct | hold | 30/30 | 1449.4/1691.0 | — | 108.3/122.5 | — | 3343.8/5015.6 | 297.5/298.5 | 62.0/62.0 | 6.2/6.2 | 5822.7/6820.9 |
| herdr-direct | silent | 30/30 | 1481.1/1730.0 | — | 328.6/1116.6 | 263.5/1055.4 | 3445.3/4171.9 | 300.3/303.0 | 61.0/64.0 | 6.1/6.1 | 4769.9/5470.5 |
| herdr-direct | cancel | 30/30 | 1426.5/1804.5 | — | 124.0/148.9 | 38.0/49.6 | 3164.1/4093.8 | 300.6/301.4 | 63.0/63.0 | 6.0/6.1 | 2465.2/3162.5 |
| herdr-direct | flood | 0/30 | 1412.8/1738.9 | — | 129.6/166.1 | — | 3953.1/4796.9 | 314.2/315.6 | 59.0/59.0 | 581.3/581.3 | 2758.3/3353.9 |
| herdr-direct | all | 120/150 | 1437.9/1738.9 | — | — | — | 3343.8/4562.5 | 299.8/314.8 | 61.0/64.0 | 6.1/581.3 | 2870.3/5974.1 |
| herdr | done | 30/30 | 1282.1/1475.0 | — | 413.5/485.9 | — | 3234.4/4000.0 | 350.9/352.1 | 57.0/57.0 | 6.1/6.1 | 2587.0/3001.6 |
| herdr | hold | 30/30 | 1224.7/1679.1 | — | 400.8/525.7 | — | 3812.5/4968.8 | 366.6/367.7 | 63.0/63.0 | 6.2/6.2 | 5678.2/6457.3 |
| herdr | silent | 30/30 | 1316.3/1611.1 | — | 1215.6/1468.3 | 875.9/1054.7 | 3851.6/4500.0 | 354.2/356.3 | 65.0/65.0 | 6.1/6.1 | 5592.8/6004.6 |
| herdr | cancel | 30/30 | 1287.8/1631.1 | — | 443.5/531.2 | 37.3/61.9 | 3820.3/4718.8 | 358.1/359.5 | 64.0/64.0 | 6.0/6.1 | 2689.2/3279.4 |
| herdr | flood | 0/30 | 1250.9/1625.9 | — | 434.9/494.0 | — | 4234.4/4937.5 | 371.0/377.0 | 60.0/60.0 | 581.3/581.3 | 2906.9/3560.9 |
| herdr | all | 120/150 | 1274.6/1611.1 | — | — | — | 3781.2/4734.4 | 358.1/372.3 | 63.0/65.0 | 6.1/581.3 | 3023.9/5985.2 |

The [fixture definitions](acceptance-results.md#measurement-boundaries)
still apply with these changes. Rust now records [internal milestones](src/trace.rs)
on the same monotonic clock as the worker. Commit ends immediately after the
transaction returns. A separate read-only observer still verifies visibility.
Receipt means the first blocker or completed response recognized by the parser,
or final classification if no complete response arrived. Worker exit is the
monitor observation. Callback start precedes process creation and queue return
is the observed exit or timeout. The receiver column ends when the local
recorder starts. The normal exit marker precedes physical exit, so the
completion figure includes final worker teardown. Herdr exposes a decision
and receipt but no comparable durable commit. The user workstation remained
in use. The meter samples every 5 ms, can miss brief peaks and counts shared
pages per process. Cold launch uses fresh processes and state with OS caches intact.

[Warm startup](evidence/hardened-warm.jsonl) reused one caller shell, Rust journal and Herdr session. One priming job per path is excluded from the 90 measured completions. All 93 produced one notice.

| Path | Worker entry ms | Exit marker to receiver ms |
|---|---:|---:|
| rust | 59.6/68.5 | 40.0/47.2 |
| herdr-direct | 708.2/850.9 | 121.7/150.9 |
| herdr | 731.0/814.0 | 490.0/557.4 |

## Live OpenCode and Desktop

Three OpenCode GLM-5.4 agents reviewed admission, durability and scheduling using synthetic descriptions. Seven native agents worked on implementation, packaging, review and tests. Go calls used max effort, serial execution and denied tool permissions. The user had confirmed balance fallback was off. The usage API showed included capacity before dispatch.

[Six fresh calls](evidence/hardened-glm.jsonl) alternated Rust and Herdr. Both capacity-specified prompts returned `BOXES-12`. Four missing-capacity jobs requested input. CLI startup, model work and validation took 4.001–5.600 seconds. The wrapper emits normalized answers after provider exit. Two wrappers held the result open for 3.5 seconds. This measures handling of an open stream after a reply, not provider streaming behavior.

[All 18 replays](evidence/hardened-replay.jsonl) matched. Each path received identical text. Median reply-to-local-receiver times were 35.5 ms for Rust, 105.4 ms for direct Herdr and 384.5 ms for the shim. Six replies do not establish provider tail latency.

The disconnected test used the real Codex CLI with an empty profile and a nonexistent test thread. It preserved `BOXES-12` as finished and exposed delivery as uncertain with one pending notice. Five processes were counted and none remained. This did not disconnect an existing signed-in session.

The initial live probe requested the default concurrency of four while its approval specified one. The engine rejected it before reservation. A read showed no job and the pending list was empty. The corrected request specified one. The live matrix pairs a busy completion with an idle blocker, then a busy blocker with an idle completion. Each delivery needs a matching turn and verified receipt before acknowledgment.

The first pair passed. The completion queued at 17:22:42.670 UTC while the lead was busy. Its turn began at 17:23:20 UTC, the same second the prior turn ended. GLM returned `BAGS-16`. That turn ended at 17:23:32 UTC. The missing-capacity blocker queued at 17:24:44.102 UTC, about 72 seconds into idle time. The matching turn began at 17:24:52 UTC, about eight seconds later. Both notices matched the original thread, job and event. The CLI reported a resume warning in each case. Both events were acknowledged once and the pending list was empty. Desktop turn times have one-second resolution.

The second pair also passed. The busy blocker queued at 17:25:11.527 UTC.
At 17:25:23 UTC, the previous turn ended and the matching turn began.
GLM requested the missing capacity for 307 marbles. That turn ended at
17:25:33 UTC. The completion queued at 17:26:53.832 UTC, about 81 seconds
into idle time. The matching turn started at 17:27:02 UTC, about eight
seconds later. The verified report was `BAGS-20`. At 16 marbles per bag,
19 bags hold only 304 marbles.

Both commands again returned resume warnings. No intervening manual input
or scheduled wake was observed in either idle interval. All four jobs had
one matching acknowledged event each, and the pending list was empty.
These observations establish the tested cases, not a delivery guarantee.

## Trust boundary and reproduction

The caller supplies the [approved policy](prototype.md#first-job-and-approval)
outside the worker packet. Grant creation still requires a trusted lead.
Journal checks use Windows user-scoped DPAPI. Arbitrary code running as the
same Windows user, complete rollback to a valid old database or a second
independent state directory are outside this protection. Reports are stored
in plaintext. Admission integrity includes a scan of job identities. Very
large histories and long-term tombstone growth need separate testing.

[Build inventory](evidence/hardened-manifest.txt) records the working source
hashes, CLI versions, package digest and dependency licenses. The Rust
directory is local working-tree content. The base commit by itself cannot
reconstruct it. Checks from `core/orchestration` used the following commands.

```powershell
cargo fmt --check
cargo clippy --offline --locked --all-targets -- -D warnings
cargo build --release --locked --offline --bin orchestrator --examples
cargo test --release --locked --offline --no-fail-fast
cargo test --release --locked --offline --example scorecard
pwsh -NoProfile -File ./packaging/windows.ps1
pwsh -NoProfile -File ./packaging/windows.ps1 -VerifyOnly
./target/release/examples/acceptance.exe suite 1 30 target/hardened.jsonl
./target/release/examples/scorecard.exe target/hardened.jsonl --gate
pwsh -NoProfile -NonInteractive -File tests/warm.ps1 -Rounds 30 > target/hardened-warm.jsonl
pwsh -NoProfile -NonInteractive -File tests/replay.ps1 -File target/hardened-glm.jsonl > target/hardened-replay.jsonl
$cli=(Resolve-Path "$env:APPDATA/npm/node_modules/@openai/codex/node_modules/@openai/codex-win32-x64/vendor/x86_64-pc-windows-msvc/bin/codex.exe").Path
./target/release/examples/disconnected.exe $cli
```

Use fresh output names. For offline replay use
[evidence/hardened-glm.jsonl](evidence/hardened-glm.jsonl) as the input file.
To regenerate it, follow the [live capture procedure](acceptance-results.md#reproduction)
with approved billing and run `./target/release/examples/benchmark.exe --live-one $oc $trial`
once per trial from 1 through 6. A14 separately uses [real queue tests](prototype.md)
and independent Desktop turn history.

From the repository root the checks were

```powershell
pwsh -NoProfile -NonInteractive -File core/orchestration/tests/compat.ps1 -Packaged
pwsh -NoProfile -NonInteractive -File core/orchestration/tests/interactive.ps1
pwsh -NoProfile -NonInteractive -File skills/orchestrator-mode/tests/test-portability.ps1
pwsh -NoProfile -NonInteractive -File skills/orchestrator-mode/tests/test-desktop-job.ps1
python -B skills/skill-doctor/scripts/skill_doctor.py .
python -B scripts/build-docs.py --check
python -B -c "import runpy, pathlib; m=runpy.run_path('scripts/build-docs.py'); root=pathlib.Path.cwd(); errors=m['check_links'](root,list((root/'core/orchestration').glob('*.md'))); print(errors); raise SystemExit(bool(errors))"
```
