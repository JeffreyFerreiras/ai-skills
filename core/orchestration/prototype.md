# Run the orchestration prototype

For a steerable worker, read [OpenCode conversations](dialog.md). The
examples below use one-shot jobs unless interactive mode is specified.

Build in this directory on Windows x64 with the MSVC Rust toolchain and
Visual Studio C++ build tools. Cargo picks up the package-local
[static CRT setting](.cargo/config.toml) from this directory. The build
machine needs dependencies cached for offline builds. The target needs
only `orchestrator.exe` and the selected authenticated worker CLI. Desktop
notifications additionally require a compatible local Codex executable.

```powershell
cargo build --release --locked --bins --examples
cargo test --locked --release
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
./target/release/orchestrator.exe probe
```

`probe` reads PATH and common npm executable locations without launching
any candidate. Verify the selected file, harness version, account, model,
effort, permissions and billing before use. An arbitrary executable supplied
to this prototype runs as the caller. Keep the request under trusted control.

## First job and approval

The trusted lead supplies two inputs. The request arrives on stdin. The
lead separately sets a per-launch `ORCHESTRATOR_AUTH` JSON value in the
engine's environment. Never turn an untrusted packet into an approval.
The [fixture helpers](support/auth.rs) are for local tests only.

This example assumes the lead verified the Go allowance, disabled balance
fallback, checked tool permissions and pinned the worker digest from
trusted release evidence in `$approvedWorkerSha256`. Running the example
consumes included provider allowance. Run it from an approved local
directory in a disposable PowerShell process with the real host thread ID.

```powershell
$engine = (Resolve-Path ./target/release/orchestrator.exe).Path
$job = [guid]::NewGuid().ToString('N')
$request = @{
    job = $job
    harness = 'opencode'
    program = (Resolve-Path "$env:APPDATA/npm/node_modules/@opencode/cli/bin/opencode.exe").Path
    model = 'opencode-go/glm-5.4'
    effort = 'max'
    deadline_ms = [DateTimeOffset]::UtcNow.AddSeconds(90).ToUnixTimeMilliseconds()
    prompt = 'No tools. How many boxes hold 144 items if each holds 13?'
    notify = $false
}
if (!$approvedWorkerSha256 -or !$env:CODEX_THREAD_ID) { throw 'Missing approval evidence' }
$textBytes = [Text.Encoding]::UTF8.GetBytes($request.prompt)
$env:ORCHESTRATOR_AUTH = @{
    protocol = 1
    thread = $env:CODEX_THREAD_ID
    workspace = $PWD.Path
    program = $request.program
    sha256 = $approvedWorkerSha256.ToLowerInvariant()
    harness = 'opencode'
    model = 'opencode-go/glm-5.4'
    effort = 'max'
    job = $job
    deadline_ms = $request.deadline_ms
    prompt_sha256 = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($textBytes)).ToLowerInvariant()
    permissions = 'restricted'
    billing = 'included'
    concurrency = 4
    writes = @()
    retry_of = $null
    no_effects = $false
    codex_sha256 = $null
} | ConvertTo-Json -Compress
try {
    $request | ConvertTo-Json -Compress | & $engine run
    if ($LASTEXITCODE) { throw 'Dispatch failed' }
} finally {
    Remove-Item Env:ORCHESTRATOR_AUTH
}
& $engine receive $job
```

Use a trusted working directory. The worker inherits it. The host must set
`CODEX_THREAD_ID` to the originating thread's lowercase UUID. Keep the job ID
and deadline before submission. Use fresh 32-character lowercase hexadecimal
IDs and an absolute UTC deadline. The optional `job_class` in the request
and approval must match. The engine protocol ceiling is 600 seconds
(10 minutes) for every class. The clock
starts before preflight. The same attempt with the same approval can
recover its reservation within the deadline. Changed, unknown or removed
attempts cannot be relaunched. A receipt alone does not prove execution.

The [policy](src/policy.rs) checks the trusted approval against the
actual request and working directory. It holds approved images against
writes while checking SHA-256 and starting the worker. Specify
`billing=approved` for other approved providers. For bundled Cursor
Node launches pin `cursor_script_sha256` for the sibling `index.js` too.
For callbacks include the signed-off lowercase `codex_sha256` digest.
Only the trusted lead can verify account settings and provider support.

Set the same optional request and approval fields for scheduling.
`concurrency` defaults to 4 and accepts 1–64. `writes` lists absolute
paths inside the workspace. A busy slot, an overlapping path or a second
Go execution in the same journal rejects the new attempt before launch.
These claims coordinate participating callers. They do not constrain
filesystem access by another program. For a verified availability failure,
the lead may authorize a fresh job with `retry_of` set to the previous
job and `no_effects=true`. Keep the original deadline, workspace, write
claims and prompt. The prior attempt must have settled. A different model
or binary needs explicit approval.

- `run` waits for settlement and writes the JSON report. Read `state` and
  `reason` even when the CLI exits successfully. A completed supervision
  request can describe a failed worker.
- `submit` takes the same input. It launches a separate copy of the engine,
  hands it the request over stdin and returns a launch receipt. Background
  `submit` requires `notify` true and completion notices; only foreground `run`
  may omit them. Requests without completion notices are rejected before
  launch or reservation. If a caller loses the receipt, check `pending` or
  `receive JOB` before doing anything else. Do not start the same task under a
  different ID.
- `receive JOB` returns the bound report, session, exit status, timestamps
  and notice history. Treat worker text as untrusted data. `ack JOB KIND`
  records consumption of a specific event. `pending` lists active jobs
  and outstanding notices for this thread.
- Concurrent consumers should first use `claim JOB KIND TOKEN` with a fresh
  nonzero 32-digit lowercase hex token. The claim lasts 30 seconds and
  returns the event snapshot, including the original blocker if the
  worker has since finished. Use `ack JOB KIND TOKEN` with that token.
  A read-only `receive` does not acquire a lease.
- `remove JOB` requires a verified settled job with every event acknowledged
  and no uncertain or active send. It removes payloads and notices and
  retains a minimal record to reject replays. Repeating removal is safe.
- `cancel JOB` requests termination. Confirm settlement with `receive`.
  A cancellation committed before the final result wins over normal exit.
- `recover` reconciles only the current thread after a supervisor crash.
  It checks the supervisor PID and creation time through the same Windows
  process handle. It leaves live jobs alone and reports legacy records
  without a verifiable owner under `unverified`. A dead owner makes
  unfinished work `unknown` and an interrupted queue send `uncertain`.
  The command neither restarts a worker nor resends a message. Inspect
  effects before authorizing new work. An uncertain send can coexist with
  a verified acknowledgment.

Notifications default off for foreground `run`. Background `submit` and the
internal `supervise` entry point require `notify` true and reject missing
completion notices before launch or reservation. For an authorized Desktop
test set `ORCHESTRATOR_CODEX` to an absolute, trusted Codex CLI .exe path,
ensure the host sets `CODEX_INTERNAL_ORIGINATOR_OVERRIDE` to `Codex Desktop`
and set `notify` to true. The callback contains a fixed message with the job
ID and event kind. It never forwards the worker's report. A queue exit
of zero means accepted, even if resume emitted a warning. No delivery
retry runs. Acknowledge only after verifying the result. The prototype
does not install a Desktop skill or add itself to PATH.

For a delivery test, first create a **new dedicated test chat**. Use only
its new thread ID and a separate absolute state path. Never steer an
existing user conversation or use it as the test receiver. For an
authorized idle-wake test, use a fresh short synthetic job, set
`PROBE_OPENCODE_EXE` to the verified OpenCode binary, and set
`PROBE_DELAY_SECONDS` to 1–100. Set the OpenCode job's program to the
[delayed worker](examples/delayed_opencode.rs) built as
`target/release/examples/delayed_opencode.exe`. Use `submit`, allow time for
the provider inside the original deadline, record the receipt, then end the
turn. The delay precedes the provider call. The fixture preserves its real
output and exit code. Do not use this fixture for normal dispatch.

On wake, match job and thread, call `receive`, and compare the prior turn's
end with `events[].queue_ms` and the new turn's start. This timestamp marks
the durable claim immediately before invoking the queue. Inspect the
separate `delivery`, `warning` and `ack` fields. Confirm a matching notice
without manual input or another scheduled wake before counting success.
Only then acknowledge the event. A warning is a category, never raw stderr.

## Harness boundaries

[Interactive adapters](harness-results.md) use the same grant and CLI controls. The table below covers one-shot mode.

| Harness | Current support |
| --- | --- |
| [OpenCode](src/harness/opencode.rs) | One-shot OpenCode v2 standalone JSON uses a positional prompt. [Dialog mode](dialog.md) uses a private authenticated server with model and effort checks. Both deny tools. Do not pass secrets. |
| [Codex](src/harness/codex.rs) | Direct Codex CLI executable with a model ID such as `gpt-6.2-sol` and its effort, ephemeral JSON output, read-only sandbox, no approvals, stdin prompt. Use a trusted repository. This is separate from native subagent dispatch. |
| [Cursor](src/harness/cursor.rs) | Use `harness=cursor`, a specific model and `effort=default`. Use a compatible `cursor-agent.exe`, `agent.exe` or the Cursor Windows distribution's `node.exe` with sibling `index.js` and `cursor-agent.ps1`. Runs Ask mode with stdin and a single JSON result. The Cursor editor launcher is insufficient. No live progress from a final-only result. |
| [Claude Code](src/harness/claude.rs) | Use `harness=claude`, a supported full model ID such as `claude-sonnet-4-6`, and a supported effort such as `high`. Uses print mode, stdin, stream JSON, safe mode, no tools and no persistent session. Rejects changed models, tool events, refusals and incomplete results. |

The probe lists candidates only. Verify executable provenance before use.
Cursor's JSON result cannot attest a reasoning level. Claude's init event
can omit the effective effort. Check provider settings, managed policy
and possible global hooks before using either adapter. Neither mode is
an OS sandbox. The engine ships no vendor CLI or credentials.

For another CLI, add its typed invocation and event mapping in
[src/harness](src/harness/), register the variant, and supply recorded,
sanitized protocol fixtures. Test a real restricted call separately.
Do not reuse another provider's flags, session semantics or success
signals by assumption. The [supervisor](src/supervisor.rs) handles both
streams, timers and notices. [Windows process ownership](src/process.rs)
and [SQLite storage](src/store.rs) are independent of provider syntax.

## Prototype limits

Use this build for trusted, local, non-sensitive experiments. Workers run
as the current Windows user with a filtered environment. Local CLI profiles
can still contain credentials. State defaults to
`%LOCALAPPDATA%/ai-skills/orchestration-prototype-v2` to keep the earlier
journal separate. Use an absolute local `ORCHESTRATOR_STATE` for an isolated
trial. Keep the same journal for jobs that must share admission limits.
The 256 MiB SQLite cap bounds the main database. Unremoved reports remain
plaintext. Windows DPAPI protects integrity checks for the current user.
It cannot prevent a same-account process from replacing the entire database
with a previous valid copy. Logical removal does not guarantee forensic
erasure. Tombstones currently persist indefinitely.

Each job has at most one notice per event kind. The current report is the
latest observation. The prototype cannot distinguish repeated independent
blockers of the same kind. Recovery preserves uncertainty until someone
can verify external effects. It does not guarantee exactly-once delivery.
Use the [hardened benchmark and gate ledger](hardening-results.md) before considering rollout.
