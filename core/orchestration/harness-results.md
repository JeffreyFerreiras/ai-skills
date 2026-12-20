# Rust dialog verification, 20 December 2026

The repository's [orchestrator-mode skill](../../skills/orchestrator-mode/SKILL.md)
bundles the Windows x64 supervisor from version 0.3.0. It needs PowerShell
7.3+ for the [bridge](../../skills/orchestrator-mode/references/rust-jobs.md)
and a separately installed, configured CLI for the chosen provider. The
engine starts no Herdr service or terminal. This change does not replace an
installed skill or remove hooks from a user's profile.

## What was exercised

| Harness | Evidence | Limit |
| --- | --- | --- |
| OpenCode | [Live GLM 5.4 dialog run](dialog-results.md) and six recorded GLM cases replayed successfully | Replay checks parsing, with no new provider timing measurement. |
| Codex CLI 0.174.0 | The real app-server steered a streaming turn, accepted a queued follow-up and resumed the same thread under a new supervisor. The correction required a matching turn and user echo. | Four requests to a controlled local model endpoint using the GPT-5.4 high configuration. |
| Claude Code 2.1.353 | The real stream-json client confirmed cancellation before replacement, followed up and resumed with context. | Four requests to a controlled local endpoint using Sonnet 4.6 high and an isolated home. |
| Cursor Agent 2026.12.15-99da7c2 | The real CLI negotiated ACP version 1 and advertised session loading. Both create and load returned authentication required. | Steering, cancellation, follow-up, acknowledgment and continuation passed with a synthetic peer only. Authenticated Cursor execution remains unverified. |

The native CLI probes used fresh test sessions. They exercised the adapters
during development. The final release [test log](evidence/harness-tests.txt)
covers 36 unit tests and eight process suites with synthetic peers, including
[the three native protocols](tests/wires.rs). These checks cannot establish
model quality, live account access or provider latency.

OpenCode uses an authenticated loopback connection and a protected session
snapshot. The other clients use private standard streams and their own
session storage. Removing a job deletes its local continuation data and
does not erase vendor history. The skill uses these jobs for restricted,
tool-free work. See [dialog lifecycle](dialog.md) for acknowledgment rules.

## Desktop delivery

A newly created, dedicated Codex Desktop chat was idle for about 24 seconds
before a synthetic worker queued a completion through the bundled bridge.
The chat started a new turn about 2.6 seconds after enqueue, retrieved and
verified the expected result, and acknowledged it. No events remained
pending. The queue client reported `resume_failed` despite that observed
delivery. This was a single completion trial. A queue response alone cannot
prove delivery. Use a new disposable chat for each live callback test.

## Repeatable checks

From `core/orchestration` on a [Windows build host](packaging/README.md)
with cached dependencies, run the following checks.

```powershell
cargo fmt --check
cargo clippy --locked --offline --all-targets --message-format short -- -D warnings
cargo build --release --offline --locked --bin orchestrator --examples
cargo test --release --offline --locked --no-fail-fast
cargo test --release --locked --offline --example scorecard
pwsh -NoProfile -File ./packaging/windows.ps1
pwsh -NoProfile -File ./packaging/windows.ps1 -VerifyOnly
./target/release/examples/benchmark.exe --fixture 1
pwsh -NoProfile -NonInteractive -File tests/replay.ps1 -File evidence/hardened-glm.jsonl
```

From the repository root, check the relocated package and bundled skill.

```powershell
pwsh -NoProfile -NonInteractive -File core/orchestration/tests/compat.ps1 -Packaged
pwsh -NoProfile -NonInteractive -File skills/orchestrator-mode/tests/test-rust-job.ps1
python -B skills/skill-doctor/scripts/skill_doctor.py .
python -B scripts/build-docs.py --check
```

The verified supervisor SHA-256 was
`249980fe62b0531a5b742877630db18c9ffba544a63332cd28b04e495627672e`.
Relocation on the development machine leaves the clean-account portability
gate open.

## Historical comparisons

For an intentional comparison only, point `ORCHESTRATOR_BENCHMARK_BASELINE`
at the absolute path of the [archived skill directory](https://github.com/JeffreyFerreiras/ai-skills/tree/edb851131e717f72e1d41d55fe6b5f73e0b694d9/skills/orchestrator-mode/)
in a separate checkout. Leave it unset for Rust-only tests. The
[historical acceptance matrix](acceptance-results.md) was not rerun as
part of this adapter change.
