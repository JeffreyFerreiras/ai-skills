# OpenCode dialog verification

**Windows x64 · 2026-12-20 · Rust 0.2.0 · OpenCode 2.4.5**

The [Rust dialog](dialog.md) passed two end-to-end GLM-5.4 scenarios
without Herdr. Both used `opencode-go/glm-5.4#max`, synthetic prompts,
denied tools, separate test directories and one Go job at a time. The
lead checked the three included usage windows before each scenario.
The user had confirmed balance fallback was off. Three additional
OpenCode GLM-5.4 agents independently proposed state transitions, parser
checks and a live test using a remembered random value. Native agents
worked on transport, journal and independent process tests.

## Observations

| Check | [Follow after blocker](evidence/dialog-follow.jsonl) | [Queue while busy](evidence/dialog-queue.jsonl) |
|---|---:|---:|
| Assistant text visible before steering | 36 bytes | 155 bytes |
| Original turn interrupted and correction answered | Pass | Pass |
| Corrected answer recalled a new random codename and requested bag capacity | Pass | Pass |
| Follow-up returned `BAGS-20` for 307 marbles at 16 per bag | Pass | Pass |
| Duplicate follow-up ID suppressed | Pass | Pass |
| Same provider session after fresh supervisor and server | Pass | Pass |
| Codename and inventory recalled without either in the continuation prompt | Pass | Pass |
| Acknowledged commands including both closes | 6 | 6 |
| Remaining pending jobs, commands, saved images or temporary session directories | 0 | 0 |
| End-to-end elapsed time | 21.086 s | 101.018 s |

The [test client](examples/dialog_glm.rs) waited for visible assistant text
while the answer was unfinished. It sent a new message using native
`delivery=steer` with `resume=false`, verified the exact inbox item and
required `interrupted=true` from the resume-on-interrupt endpoint. The
earlier command became interrupted. A separate verified answer echoed the
random codename from the first message. In the busy test, OpenCode had
accepted the follow-up by 91.509 s, before the corrected answer at
93.685 s. Ordinary queue delivery was observed at 93.726 s. The answer
arrived at 96.048 s. These are elapsed client observations and include
polling and model time. They do not measure provider throughput.

Each scenario stopped the first server, restored its protected database in
a new temporary directory and verified the same session ID and model. The
second prompt omitted both the codename and inventory. The lead acknowledged
the command replies and job notices, repeated the close acknowledgment,
checked for an empty pending list, removed both jobs and checked the database.
Only sanitized stage events are retained in the linked traces.

Early trials exposed an unavailable model in a new provider database and a
pagination cursor present even for a single message. The transport now
references the approved Go key through the environment. The parser checks
page length rather than interpreting cursor presence as truncation. A
synthetic Windows test once encountered access denied during concurrent
journal use. The cause was not reproduced. The engine now rechecks transient
sidecar sharing failures without skipping identity checks. The schema
migration fixture was corrected to remove every new table from the old
database it constructs.

## Build and checks

[Release test output](evidence/dialog-tests.txt) records 25 unit tests and
seven process suites. [The dialog process test](tests/dialog.rs) uses a
synthetic authenticated loopback provider and local queue recorder. It covers
partial text, command authorization, foreign callers, stale corrections,
uncertain interruption, queued input, blocker and completion notifications,
cancellation and a stalled request at deadline. The snapshot test rejects a
modified image before restore. The release and earlier follow-after-blocker
builds differ in build identity after a test-only source change. The busy
test used the final packaged executable.

- Executable SHA-256 `32DE3E52758CBDA759D3BC2F5FF7B36C0EE6F47B6CE8746FF252CAA9F25F321D`
- ZIP SHA-256 `0A9D917FA010AAECD2F4104D4EED073BA8E6A6BA192BD35C7E4F8308A575868B`

From `core/orchestration`, the following checks passed.

```powershell
cargo fmt --check
cargo clippy --locked --offline --all-targets --message-format short -- -D warnings
cargo build --release --offline --locked --bin orchestrator --examples
cargo test --release --offline --locked --no-fail-fast
pwsh -NoProfile -File ./packaging/windows.ps1
pwsh -NoProfile -File ./packaging/windows.ps1 -VerifyOnly
```

For authorized live runs, check the current Go allowance and approved binary
digest before each test. Use a fresh directory name for each execution.

```powershell
$oc=(Resolve-Path "$env:APPDATA/npm/node_modules/@opencode/cli/bin/opencode.exe").Path
$hash='860F7170DC786F96D56538B6983DA4FD1C5B52BECE8E2ECC302A5FD94760D3C6'
./target/release/examples/dialog_glm.exe --live $oc $hash target/glm-bidi-5
./target/release/examples/dialog_glm.exe --live-queue $oc $hash target/glm-bidi-6
```

From the repository root, the packaged relocation and manual backend switch
passed with `pwsh -NoProfile -NonInteractive -File core/orchestration/tests/compat.ps1 -Packaged`.
The Windows import audit now includes BCryptGenRandom and Winsock from
system libraries. No bundled Herdr files are required by the Rust route.

The [previous hardening measurements](hardening-results.md) concern the
earlier build. This test used live OpenCode delivery and a simulated Desktop
notification receiver. It did not test a new Desktop idle wake, replace the
installed skill, or establish interactive parity for Codex CLI, Claude or Cursor.
