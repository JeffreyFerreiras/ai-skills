#Requires -Version 7.3
# Invoke in a trusted PowerShell process. Supply a separate lead grant with
# the preapproved UTF-8 digest. Never splat a worker packet as an approval.
# & $bridge receive -Job $job -Event finished | ConvertFrom-Json
# & $bridge follow -Approval $control -Text $followUp
[CmdletBinding(PositionalBinding=$false)]
param(
    [Parameter(Mandatory, Position=0)]
    [ValidateSet('probe','run','submit','receive','claim','ack','pending','recover','cancel','remove',
        'dialog','watch','follow','steer','close','dialog-ack', IgnoreCase=$false)]
    [string]$Action,
    [System.Collections.IDictionary]$Approval,
    [string]$Text = '',
    [string]$CodexPath,
    [string]$Job,
    [string]$Id,
    [ValidateSet('blocked','finished','failed','timed-out','cancelled','unknown', IgnoreCase=$false)]
    [string]$Event,
    [string]$Token
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if (!$IsWindows -or [Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64') {
    throw 'The bundled engine requires Windows x64.'
}
if ($PWD.Provider.Name -ne 'FileSystem') { throw 'Use a trusted filesystem workspace.' }

$bundle = Join-Path (Split-Path $PSScriptRoot) 'bin/windows-x64'
$exe = Join-Path $bundle 'orchestrator.exe'
$start = [Diagnostics.ProcessStartInfo]::new($exe)
$start.UseShellExecute = $false
$start.CreateNoWindow = $true
$start.WorkingDirectory = $PWD.ProviderPath
$start.RedirectStandardInput = $true
$start.RedirectStandardOutput = $true
$start.RedirectStandardError = $true
$utf8 = [Text.UTF8Encoding]::new($false, $true)
$start.StandardInputEncoding = $start.StandardOutputEncoding = $start.StandardErrorEncoding = $utf8
foreach ($name in 'ORCHESTRATOR_AUTH','ORCHESTRATOR_CONTROL','ORCHESTRATOR_CEILING','ORCHESTRATOR_CODEX') {
    [void]$start.Environment.Remove($name)
}
$start.ArgumentList.Add($Action)
$launch = $Action -in 'run','submit'
$control = $Action -in 'steer','follow','close'
$body = ''
if ($launch -or $control) {
    if (!$Approval -or $Job -or $Id -or $Event -or $Token) {
        throw 'Supply the explicit lead approval, including its own IDs.'
    }
    $Job = $Approval.job
    $grant = ConvertTo-Json -InputObject $Approval -Depth 5 -Compress
    if ($launch) {
        if (!$Text -or $Approval['job_class'] -cnotin 'routine','complex','difficult') {
            throw 'Expected approved text and job_class.'
        }
        if ($Action -eq 'submit' -and (!$CodexPath -or !$Approval['codex_sha256'])) {
            throw 'Background jobs require CodexPath and codex_sha256 for completion notices.'
        }
        if ([bool]$CodexPath -ne ($null -ne $Approval['codex_sha256'])) {
            throw 'Supply both CodexPath and codex_sha256 for notifications, or neither.'
        }
        if ($CodexPath) { $start.Environment['ORCHESTRATOR_CODEX'] = $CodexPath }
        $start.Environment['ORCHESTRATOR_AUTH'] = $grant
        # Project only scheduling and worker fields. Rust verifies the actual
        # text, deadline, workspace, thread and images against the grant.
        $request = @{prompt=$Text; notify=[bool]$CodexPath}
        foreach ($key in 'job','harness','program','model','effort','deadline_ms','job_class',
            'concurrency','writes','retry_of','no_effects','interactive','continue_from') {
            if ($Approval.Contains($key)) { $request[$key] = $Approval[$key] }
        }
        $body = ConvertTo-Json -InputObject $request -Depth 5 -Compress
    } else {
        if ($CodexPath -or ($Action -eq 'close' -and $Text) -or ($Action -ne 'close' -and !$Text)) {
            throw 'Supply only the approved text for follow or steer, and no text for close.'
        }
        $Id = $Approval.id
        $start.Environment['ORCHESTRATOR_CONTROL'] = $grant
        $body = $Text
    }
} elseif ($Approval -or $CodexPath -or $Text) {
    throw 'Unexpected launch or control parameters.'
}

foreach ($value in $Job,$Id,$Token) {
    if ($value -and $value -cnotmatch '\A(?!0{32})[0-9a-f]{32}\z') { throw 'Invalid job, command or claim ID.' }
}
if (!$launch -and $Action -notin 'probe','pending','recover') {
    if (!$Job) { throw 'Missing job ID.' }
    $start.ArgumentList.Add($Job)
} elseif (!$launch -and $Job) { throw 'Unexpected job ID.' }
if ($control -or $Action -eq 'dialog-ack') {
    if (!$Id) { throw 'Missing command ID.' }
    $start.ArgumentList.Add($Id)
} elseif ($Id) { throw 'Unexpected command ID.' }
if ($Action -in 'claim','ack') {
    if (!$Event -or ($Action -eq 'claim' -and !$Token)) { throw 'Missing event or claim token.' }
    $start.ArgumentList.Add($Event)
    if ($Token) { $start.ArgumentList.Add($Token) }
} elseif ($Token -or ($Event -and $Action -ne 'receive')) { throw 'Unexpected event or token.' }

function Confirm-Reply([string]$Line) {
    $reply = ConvertFrom-Json -InputObject $Line -AsHashtable -NoEnumerate
    if ($Job -and $reply.job -cne $Job) { throw 'Unconfirmed job ID.' }
    if ($Action -eq 'submit' -and
        ($reply.thread -cne $env:CODEX_THREAD_ID -or $reply.deadline -ne $Approval.deadline_ms)) {
        throw 'Unconfirmed launch. Inspect pending jobs before retrying.'
    }
    if ($Action -in 'run','receive','claim') {
        if ($reply.owner -cne $env:CODEX_THREAD_ID) { throw 'Report belongs to another thread.' }
        if ($Event -and !($reply.events | Where-Object kind -CEQ $Event)) {
            throw 'Report has no matching event.'
        }
    }
    if ($control -and ($reply.id -cne $Id -or $reply.kind -cne $Action)) {
        throw 'Unconfirmed command. Inspect dialog history before retrying.'
    }
    $Line
}

# Trust the installed package, never a PATH candidate. Hold the verified
# image against replacement until the CLI has finished starting its children.
$pins = @(Get-Content -LiteralPath "$bundle/SHA256SUMS" | Where-Object { $_ -cmatch '^[a-fA-F0-9]{64}  orchestrator\.exe$' })
$image = [IO.File]::Open($exe, 'Open', 'Read', 'Read')
try {
    if ($pins.Count -ne 1 -or (Get-FileHash -InputStream $image).Hash -ne $pins[0].Substring(0,64)) {
        throw 'Bundled engine checksum mismatch.'
    }
    $client = [Diagnostics.Process]::Start($start)
    try {
        $errors = $client.StandardError.ReadToEndAsync()
        $client.StandardInput.Write($body)
        $client.StandardInput.Close()
        if ($Action -eq 'watch') {
            while ($null -ne ($line = $client.StandardOutput.ReadLine())) { Confirm-Reply $line }
        } else {
            $output = $client.StandardOutput.ReadToEnd()
        }
        $client.WaitForExit()
        $diagnostic = $errors.GetAwaiter().GetResult().Trim()
        if ($client.ExitCode) { throw "Engine $Action failed. $diagnostic" }
        if ($Action -notin 'watch','remove','cancel','dialog-ack','ack') {
            if (!$output) { throw 'Missing engine reply.' }
            Confirm-Reply $output.TrimEnd()
        }
    } finally { $client.Dispose() }
} finally { $image.Dispose() }
