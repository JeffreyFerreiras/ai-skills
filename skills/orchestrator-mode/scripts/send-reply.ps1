# Run inside a local Herdr child. The deadline includes time queued behind other replies.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('\At[a-z0-9]+\z')][string]$Lead,
    [Parameter(Mandatory)][ValidatePattern('\A[a-zA-Z0-9_-]{8,32}\z')][string]$Id,
    [Parameter(Mandatory)][ValidatePattern('\A[^\p{C}<>\u2028\u2029]{1,96}\z')][string]$Report,
    [Parameter(Mandatory)][DateTimeOffset]$Deadline
)

$ErrorActionPreference = 'Stop'
$hc = (Resolve-Path "$PSScriptRoot/../bin/windows-x64/hc.exe").Path
$worker = $env:HC_TERMINAL_ID
if ($worker -notmatch '^t[a-z0-9]+$') { throw 'No Herdr worker address.' }

function Read-HerdrJson {
    $json = & $hc @args
    if ($LASTEXITCODE -ne 0) { throw "Herdr failed: $json" }
    $json | ConvertFrom-Json
}

function Get-RemainingMilliseconds {
    $remaining = ($Deadline - [DateTimeOffset]::UtcNow).TotalMilliseconds
    if ($remaining -lt 1) { throw "No confirmed ACK for $Id before deadline." }
    [int][Math]::Min([Math]::Floor($remaining), [int]::MaxValue)
}

$child = Read-HerdrJson get $worker
if ($child.state -ne 'live' -or $child.parent -cne $Lead) {
    throw 'Reply target must be the parent of this live worker.'
}
$gate = [Threading.Mutex]::new($false, "Local\orchestrator-herdr-$Lead")
$owned = $false
$encoding = [Console]::OutputEncoding
try {
    # Herdr emits UTF-8 JSON even when the Windows terminal defaults to CP437.
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    try { $owned = $gate.WaitOne((Get-RemainingMilliseconds)) }
    catch [Threading.AbandonedMutexException] { $owned = $true }
    if (!$owned) { throw "Timed out queuing $Id." }
    $attempts = 0
    $previousTurn = -1
    while ($true) {
        $null = Get-RemainingMilliseconds
        $target = Read-HerdrJson get $Lead
        if ($target.state -ne 'live' -or $target.status.app -ne 'codex') {
            throw 'Expected a live Codex lead.'
        }
        if ($target.status.state -in 'blocked','error') { throw 'Lead needs attention.' }
        if ($target.status.state -in 'idle','done') {
            $screen = (Read-HerdrJson read --json --lines 100 $Lead).text
            if ($screen -cmatch "(?m)^• ACK $Id[ \t]*\r?$") {
                return [pscustomobject]@{ Id=$Id; Worker=$worker; Lead=$Lead; Attempts=$attempts; Ack=$true }
            }
            # Never press a key to submit a draft or repeat an uncertain send.
            $prompt = ($screen -split "\n" | Where-Object { $_ -match '^› ' } | Select-Object -Last 1)
            if ($target.turn -gt $previousTurn -and ([string]$prompt).TrimEnd() -eq '› Ask Codex to do anything') {
                if ($attempts -ge 2) { throw "Missing ACK for $Id after two attempts." }
                $previousTurn = $target.turn
                $attempts++
                $null = Get-RemainingMilliseconds
                $null = Read-HerdrJson send $Lead "RESULT $Id $Report"
            }
        }
        Start-Sleep -Milliseconds ([Math]::Min(400, (Get-RemainingMilliseconds)))
    }
} finally {
    if ($owned) { $gate.ReleaseMutex() }
    $gate.Dispose()
    [Console]::OutputEncoding = $encoding
}
