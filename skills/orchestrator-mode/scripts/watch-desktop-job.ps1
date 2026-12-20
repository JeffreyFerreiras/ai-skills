#Requires -Version 7.3
# Launched by desktop-job.ps1 inside the chat's Herdr session.
param([Parameter(Mandatory)][string]$Request)

$ErrorActionPreference = 'Stop'
$PSNativeCommandArgumentPassing = 'Standard'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$hc = (Resolve-Path -LiteralPath "$PSScriptRoot/../bin/windows-x64/hc.exe").Path
$task = $Request | ConvertFrom-Json
$job = $task.job
$self = $env:HC_TERMINAL_ID
$thread = [guid]::ParseExact($task.thread,'D')
if ($job -cnotmatch '\A[0-9a-f]{32}\z' -or $self -cnotmatch '\At[a-z0-9]+\z' -or
    $env:HC_SESSION -cne ('orchestrator-' + $thread.ToString('N'))) { throw 'Invalid Desktop supervisor context.' }

function Invoke-Core {
    $json = & $hc @args
    if ($LASTEXITCODE) { throw "Herdr failed during $($args[0])." }
    $json | ConvertFrom-Json
}

function Get-Worker {
    $t = Invoke-Core get --json $address
    if ($t.address -cne $address -or $t.labels.job -cne $job -or $t.parent -cne $self -or
        !$t.created_ms -or ($created -and $t.created_ms -ne $created) -or $t.cwd -ine $task.cwd -or
        ![Linq.Enumerable]::SequenceEqual[string]($command,[string[]]$t.argv)) { throw 'Worker identity changed.' }
    $t
}

function Send-Notice([ValidateSet('finished','blocked','failed','timed-out')][string]$event) {
    # Never queue terminal text, model output, paths or a worker-supplied destination.
    $message = "Herdr Desktop job $job $event. Retrieve its verified report with desktop-job.ps1 -Receive and relay the result or blocker here."
    $info = [Diagnostics.ProcessStartInfo]::new()
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.FileName = $task.codex
    if ($task.codex -match '\.ps1$') {
        $info.FileName = "$PSHOME/pwsh.exe"
        foreach ($arg in @('-NoProfile','-NonInteractive','-File',$task.codex)) { $info.ArgumentList.Add($arg) }
    }
    foreach ($arg in @('queue','--thread',$thread.ToString('D'),'--message',$message,'--resume')) {
        $info.ArgumentList.Add($arg)
    }
    "EVENT $event UTC_MS=$([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds())"
    $queue = [Diagnostics.Process]::Start($info)
    try {
        $budget = if ($event -eq 'blocked') {
            [int][Math]::Clamp(($task.deadline - [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()),1000L,15000L)
        } else { 15000 }
        if (!$queue.WaitForExit($budget)) {
            $queue.Kill($true)
            throw 'Queue outcome unknown. Do not resend.'
        }
        "QUEUE_EXIT=$($queue.ExitCode)"
        if ($queue.ExitCode) { throw 'Queue failed. Check the retained worker report.' }
    } finally { $queue.Dispose() }
}

function Test-Blocker([string]$text) {
    foreach ($line in ($text -split '\r?\n')) {
        if ($line -match '^\s*BLOCKED:') { return $true }
        if (!$line.StartsWith('{')) { continue }
        try { $item = $line | ConvertFrom-Json -ErrorAction Stop } catch { continue }
        if ($item.type -eq 'text' -and $item.part.text -match '^\s*BLOCKED:') { return $true }
    }
    return $false
}

$parent = Invoke-Core get --json $self
if ($parent.labels.watch -cne $job -or $parent.argv[-1] -cne $Request -or
    (Invoke-Core server --json status).core.id -cne $task.core) { throw 'Mismatched supervisor binding.' }
$created = $null
$blocked = $false
$event = 'failed'
try {
    if ([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() -ge $task.deadline) {
        $event = 'timed-out'
    } else {
        [string[]]$command = @($task.program) + @($task.arguments)
        $launch = Invoke-Core run --json --bg --parent $self --no-notify --label "job=$job" --cwd $task.cwd -- @command
        $address = $launch.address
        if ($address -cnotmatch '\At[a-z0-9]+\z') { throw 'Unconfirmed worker launch.' }
        $created = (Get-Worker).created_ms
        while ($true) {
            $worker = Get-Worker
            $left = $task.deadline - [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
            if ($worker.state -eq 'finished') {
                if ($worker.finished_ms -gt $task.deadline) { $event = 'timed-out' }
                else {
                    $text = (Invoke-Core read --json --lines 200 $address).text
                    if (Test-Blocker $text) { $event = 'blocked' }
                    elseif ($worker.exit_code -eq 0) { $event = 'finished' }
                }
                break
            }
            if ($left -le 0) {
                $event = 'timed-out'
                $null = Invoke-Core kill --json $address
                if ((Get-Worker).state -ne 'finished') { throw 'Worker stop unconfirmed.' }
                break
            }
            # Noninteractive workers may signal a question without reporting OSC status.
            $needsInput = $worker.status.state -in 'blocked','error'
            if (!$blocked -and ($needsInput -or (Test-Blocker (Invoke-Core read --json $address).text))) {
                $blocked = $true
                Send-Notice blocked
                continue
            }
            if ($needsInput) {
                Start-Sleep -Milliseconds 500
            } else {
                $null = Invoke-Core wait --json --timeout ([Math]::Min(2,[Math]::Ceiling($left/1000))) $address
                if ($worker.status.state -in 'done','idle') { Start-Sleep -Milliseconds 250 }
            }
        }
    }
} catch {
    "SUPERVISION_ERROR $($_.Exception.Message)"
    if (!$blocked) { Send-Notice $event }
    throw
}
if (!$blocked -or $event -ne 'blocked') { Send-Notice $event }
