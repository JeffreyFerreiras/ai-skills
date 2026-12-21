# OpenCode conversations in Rust

This page documents OpenCode 2.4.5. The [other adapters](harness-results.md)
use the same control commands with native session storage and provider-specific
limits. Use a new, isolated test chat for every callback test.

The Windows x64 `orchestrator.exe` can steer a running OpenCode Go
session, read assistant output, queue another instruction, and reopen the
same conversation after shutting down the worker. This route needs the
approved OpenCode CLI 2.4.5 and Go access. It does not launch Herdr, a terminal
window, an installed service or a shell. Background `submit` requires the
approved Codex CLI completion callback and Desktop or Herdr notification origin.
The [live results](dialog-results.md)
record which boundaries were exercised.

## Start

Use [the launch contract](prototype.md#first-job-and-approval) from a trusted
working directory. Include `"interactive": true` in **both** the request and
the lead's separate approval. Keep `continue_from` absent for a new session.
Set the harness to `opencode`, the model to `opencode-go/glm-5.4` and the
effort to `max` for the tested route. Verify the included allowance and that
balance fallback is disabled before launch. Supply `OPENCODE_GO_API_KEY` in
the worker host's environment. Never put credentials in a command or prompt.
The provider runs the build agent with tool use denied.

Background `submit` requires `notify` true and a trusted completion callback;
only foreground `run` may omit notices. Use `submit` so the lead can work while
the bounded supervisor owns the server.
The initial command ID is the job ID. An interactive job remains active between
turns and holds a Go slot until closed, cancelled or expired. The original
deadline covers startup, inference and time waiting for input. The engine protocol maximum is 600 seconds (10 minutes) for every class.
Use a separate state directory from older engine builds during evaluation.
All cooperating jobs must share the same absolute local state path.

```powershell
$request.interactive = $true
$request.notify = $true
$approval.interactive = $true
$approval.codex_sha256 = $approvedCodexSha256
$env:ORCHESTRATOR_CODEX = (Resolve-Path $trustedCodexExe).Path
$env:ORCHESTRATOR_AUTH = $approval | ConvertTo-Json -Compress
try {
    $receipt = $request | ConvertTo-Json -Compress | & $engine submit | ConvertFrom-Json
    if ($LASTEXITCODE -or $receipt.job -cne $request.job -or
        $receipt.thread -cne $env:CODEX_THREAD_ID) { throw 'Unconfirmed launch' }
} finally { Remove-Item Env:ORCHESTRATOR_AUTH }
$job = $receipt.job
& $engine dialog $job
```

Here `$approval` is the lead-approved hashtable before serialization. Set the
fields before the first submission, including the signed-off Codex callback
digest and trusted executable path; set `CODEX_INTERNAL_ORIGINATOR_OVERRIDE`
to `Codex Desktop` or provide the Herdr terminal origin. The [live driver](examples/dialog_glm.rs)
is a complete test client using synthetic prompts and private state.

## Inspect and direct the worker

| Command | Behavior |
|---|---|
| `dialog JOB` | Read verified command IDs, statuses, replies, previews and acknowledgment timestamps for this thread. |
| `watch JOB` | Print changed snapshots as JSON lines until settlement or uncertainty. The preview is up to 4 KiB of assistant text. It excludes reasoning and can be incomplete. Stopping the viewer leaves the worker running. |
| `steer JOB ID` | Send a correction on stdin while one turn is active. Stage it with resume disabled, verify the pending inbox item, then interrupt and resume. A stale correction fails. An ambiguous interrupt stops the job as unknown. |
| `follow JOB ID` | Queue an instruction on stdin. OpenCode delivers it after the current work, including when answering a blocker. |
| `close JOB ID` | Stop accepting new input, drain earlier commands, stop the private server, save the continuation and publish the terminal report. |
| `dialog-ack JOB ID` | Record consumption of a terminal command, including an interruption or close. Repeating it preserves the acknowledgment timestamp. |
| `receive JOB`, `ack JOB KIND` | Read and acknowledge job-level notices separately. Use a claim token for competing consumers as described in the launch contract. |
| `cancel JOB` | Request termination of this job tree. An interrupted or uncertain job cannot serve as a continuation source. |

### Approving a command

Use the original host thread and workspace. Each control requires a fresh
32-character lowercase hexadecimal ID and a separate `ORCHESTRATOR_CONTROL`
grant. The grant binds the command kind, IDs, working directory and SHA-256 of
the exact UTF-8 input. Use no text for close. The following trusted-lead
example sends a previously approved follow-up. Never create approvals by
passing through worker output. Do not allow the shell to add a newline.

```powershell
$id = [guid]::NewGuid().ToString('N')
$kind = 'follow'
$text = 'Each bag holds 16 marbles. Return the minimum number of bags.'
$bytes = [Text.Encoding]::UTF8.GetBytes($text)
$start = [Diagnostics.ProcessStartInfo]::new($engine)
$start.UseShellExecute = $false
$start.CreateNoWindow = $true
$start.RedirectStandardInput = $true
$start.WorkingDirectory = $PWD.Path
foreach ($arg in @($kind,$job,$id)) { $start.ArgumentList.Add($arg) }
$start.Environment['ORCHESTRATOR_CONTROL'] = @{
    thread = $env:CODEX_THREAD_ID
    workspace = $PWD.Path
    job = $job
    id = $id
    kind = $kind
    text_sha256 = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).ToLowerInvariant()
} | ConvertTo-Json -Compress
$client = [Diagnostics.Process]::Start($start)
try {
    $client.StandardInput.BaseStream.Write($bytes)
    $client.StandardInput.Close()
    $client.WaitForExit()
    if ($client.ExitCode) { throw 'Unconfirmed command. Inspect dialog history.' }
} finally { $client.Dispose() }
```

A command receipt means the input was durably queued locally. `accepted`
means the authenticated provider inbox echoed the exact ID, session, kind and
text. `delivered` means the corresponding user message appeared in history.
`streaming` can precede visible text. Only `answered` carries a verified
terminal assistant answer. The supervisor checks the model, variant, agent,
finish reason and content types. A completed answer does not prove a human
read it. Acknowledge the command only after processing the result. Replaying
an identical ID and payload recovers its status. Changing either kind or text
under that ID fails. Never retry an uncertain send under a fresh ID.

## Continue or remove

After a clean close, create a newly authorized job with a fresh ID, deadline
and prompt. Set `continue_from` in the request and approval to the prior
**job** ID. Keep the same owner, workspace, worker image, model, effort and
write claims. Only one successor can consume a closed job. Always continue
from the latest verified close. Wait for settlement before starting it.

The new supervisor restores the protected OpenCode database in a temporary
directory and verifies the same provider session and empty inbox. The
[transport](src/dialog/transport.rs) checks a fresh authenticated loopback
endpoint, process ID and CLI version on every launch. It has no shared
background server. A new correction starts a new model call in the same
conversation. It cannot change text already generated.

The [journal](src/dialog_store.rs) retains a Windows user-protected
continuation snapshot, capped at 16 MiB. Prompts, replies and previews in
the local journal are plaintext. Use trusted, non-sensitive tasks only.
An abrupt supervisor crash may leave temporary data requiring inspection.
A local user with the same account privileges is outside the protection
boundary. Each job permits 32 commands including the initial prompt and
reserved close, 16 KiB per instruction and 64 KiB per answer. A full
100-message history page fails closed. Start a new conversation before the
history limit. Provider data retention is independent of local cleanup.

After verifying each outcome and acknowledging all command and job events,
`remove JOB` deletes the local command rows and saved image and preserves
deduplication records. Removing the latest job ends its continuation path.
The engine does not auto-answer permission requests, implement a general
terminal emulator, or switch the installed skill's routing.
