#Requires -Version 7.3
# Repository test. The relocated skill runs the shipped engine against the
# native test suite's fake worker, queue and private loopback dialog server.
[CmdletBinding()]
param(
    # Allow verification of a staged release before replacing the bundled files.
    [string]$Bundle = "$PSScriptRoot/../bin/windows-x64"
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-StrictMode -Version Latest
$skill = Split-Path $PSScriptRoot
$Bundle = (Resolve-Path -LiteralPath $Bundle).ProviderPath
# The distributable must work with just the declared Rust package. A stray
# legacy launcher or terminal runtime should fail the test even if never used.
$declared = @('SHA256SUMS')
foreach ($line in Get-Content -LiteralPath "$Bundle/SHA256SUMS") {
    if ($line -cnotmatch '^([A-Fa-f0-9]{64})  ([A-Za-z0-9._-]+)$') { throw 'Malformed bundle manifest.' }
    $expected = $Matches[1]
    $member = $Matches[2]
    if ($member -in $declared -or $member -in '.', '..') { throw 'Duplicate or invalid bundle member.' }
    if ((Get-FileHash -LiteralPath (Join-Path $Bundle $member)).Hash -ne $expected) { throw "Bundle mismatch $member" }
    $declared += $member
}
$actual = @(Get-ChildItem -LiteralPath $Bundle -Force | ForEach-Object Name)
$runtimes = @($actual | Where-Object {$_ -match '\.(exe|dll)$'})
if ((Compare-Object $declared $actual) -or $runtimes.Count -ne 1 -or $runtimes[0] -cne 'orchestrator.exe') {
    throw 'Unexpected runtime dependencies or incomplete release.'
}
$fixtures = @{}
Push-Location -LiteralPath "$skill/../../core/orchestration"
try {
    cargo build --locked --offline --release --bin signals-peer --bin dialog-peer --message-format=json-render-diagnostics |
        ConvertFrom-Json | Where-Object reason -eq 'compiler-artifact' | ForEach-Object {
            if ($_.target.name -in 'signals-peer','dialog-peer' -and $_.executable) {
                $fixtures[$_.target.name] = $_.executable
            }
        }
} finally { Pop-Location }
if ($fixtures.Count -ne 2) { throw 'Missing compiled fixtures.' }

function Get-TextHash([string]$Text) {
    [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($Text))).ToLowerInvariant()
}

function New-TestGrant($Program, $Job, $Prompt) {
    @{
        protocol=1; thread=$thread; workspace=$scratch; job=$Job; job_class='routine'
        harness='opencode'; model='opencode-go/glm-5.4'; effort='max'; program=$Program
        sha256=(Get-FileHash -LiteralPath $Program).Hash.ToLowerInvariant()
        prompt_sha256=Get-TextHash $Prompt
        deadline_ms=[DateTimeOffset]::UtcNow.AddSeconds(25).ToUnixTimeMilliseconds()
        permissions='restricted'; billing='included'; concurrency=4; writes=@(); no_effects=$false
    }
}

function New-TestControl($Job, $Kind, $Id, $Text) {
    @{ job=$Job; thread=$thread; workspace=$scratch; kind=$Kind; id=$Id; text_sha256=Get-TextHash $Text }
}

function Assert-Denied([scriptblock]$Call, [string]$Pattern) {
    try { $null = & $Call }
    catch {
        if ($_.Exception.Message -notmatch $Pattern) { throw }
        return
    }
    throw "Expected rejection matching $Pattern"
}

function Wait-Command($Job, $Id, $Status) {
    $limit = [DateTimeOffset]::UtcNow.AddSeconds(8)
    do {
        $dialog = & $bridge dialog -Job $Job | ConvertFrom-Json
        $item = $dialog.commands | Where-Object id -eq $Id
        if ($item -and $item.status -eq $Status) { return $item }
        Start-Sleep -Milliseconds 50
    } while ([DateTimeOffset]::UtcNow -lt $limit)
    throw "Did not reach $Status for $Id"
}

$thread = [guid]::NewGuid().ToString()
$unique = [guid]::NewGuid().ToString('N')
$scratch = [IO.Directory]::CreateTempSubdirectory("Rust bridge $unique ").FullName
$bridge = Join-Path $scratch 'scripts/rust-job.ps1'
$envForTest = @{
    CODEX_THREAD_ID=$thread; CODEX_INTERNAL_ORIGINATOR_OVERRIDE='Codex Desktop'
    CODEX_HOME="$scratch/codex"; CODEX_APP_TOOLS_PIPE_PATH=$null
    ORCHESTRATOR_STATE="$scratch/state"; ORCHESTRATOR_AUTH='untrusted'; ORCHESTRATOR_CONTROL='untrusted'
    ORCHESTRATOR_CODEX='ignored'; OPENCODE_GO_API_KEY=$null
    PATH="$env:SystemRoot\System32;$env:SystemRoot"
}
$saved = @{}
$active = $null
Push-Location -LiteralPath $scratch
try {
    $null = New-Item scripts,bin -ItemType Directory
    Copy-Item -LiteralPath "$skill/scripts/rust-job.ps1" -Destination $bridge
    Copy-Item -LiteralPath $Bundle -Destination "$scratch/bin/windows-x64" -Recurse
    $worker = Join-Path $scratch 'signals.exe'
    $server = Join-Path $scratch 'dialog.exe'
    Copy-Item -LiteralPath $fixtures.'signals-peer' -Destination $worker
    Copy-Item -LiteralPath $fixtures.'dialog-peer' -Destination $server
    foreach ($key in $envForTest.Keys) {
        $saved[$key] = [Environment]::GetEnvironmentVariable($key)
        [Environment]::SetEnvironmentVariable($key, $envForTest[$key])
    }

    $prompt = 'fragmented'
    Set-Content -LiteralPath case -Value $prompt -NoNewline
    $grant = New-TestGrant $worker $unique $prompt
    $grant.job_class = 'complex'
    $grant.deadline_ms = [DateTimeOffset]::UtcNow.AddSeconds(178).ToUnixTimeMilliseconds()
    $notificationHash = $grant.sha256
    $grant.codex_sha256 = $notificationHash
    Assert-Denied { & $bridge run -Text $prompt } 'explicit lead approval'
    Assert-Denied { & $bridge run -Approval $grant -Text $prompt } 'CodexPath'
    Assert-Denied { & $bridge run -Approval $grant -CodexPath $worker -Text 'changed' } 'request_mismatch'
    $bad = $grant.Clone()
    $bad.sha256 = '0' * 64
    Assert-Denied { & $bridge run -Approval $bad -CodexPath $worker -Text $prompt } 'image_changed'
    $bad = $grant.Clone()
    $bad.codex_sha256 = '0' * 64
    Assert-Denied { & $bridge run -Approval $bad -CodexPath $worker -Text $prompt } 'image_changed'
    $report = & $bridge run -Approval $grant -CodexPath $worker -Text $prompt | ConvertFrom-Json
    $queued = Get-Content calls -Raw | ConvertFrom-Json -NoEnumerate
    if ($report.state -ne 'finished' -or $report.report -cne 'one 🌿 三' -or
        $report.events[0].delivery -ne 'accepted' -or $queued[2] -cne $thread -or
        $queued[4] -notmatch "$unique finished" -or $queued[4].Contains($report.report)) {
        throw 'Unexpected worker report or callback.'
    }
    Assert-Denied { & $bridge receive -Job $unique -Event failed } 'no matching event'
    $env:CODEX_THREAD_ID = [guid]::NewGuid().ToString()
    try { Assert-Denied { & $bridge receive -Job $unique } 'Engine receive failed' }
    finally { $env:CODEX_THREAD_ID = $thread }
    $verified = & $bridge receive -Job $unique -Event finished | ConvertFrom-Json
    if ($verified.report -cne $report.report -or $verified.events[0].ack) { throw 'Unexpected callback read.' }
    $token = [guid]::NewGuid().ToString('N')
    $claim = & $bridge claim -Job $unique -Event finished -Token $token | ConvertFrom-Json
    if (!$claim.events[0].claim_until) { throw 'Missing claim lease.' }
    Assert-Denied { & $bridge remove -Job $unique } 'Engine remove failed'
    & $bridge ack -Job $unique -Event finished -Token $token
    & $bridge remove -Job $unique

    # These IDs and literals belong to core/orchestration/support/dialog.rs.
    $job = '1' * 32
    $next = '5' * 32
    $grant = New-TestGrant $server $job 'start'
    $grant.interactive = $true
    Assert-Denied { & $bridge submit -Approval $grant -Text 'start' } 'completion notices'
    Assert-Denied { & $bridge submit -Approval $grant -CodexPath $worker -Text 'start' } 'completion notices'
    $grant.codex_sha256 = $notificationHash
    Assert-Denied { & $bridge submit -Approval $grant -Text 'start' } 'completion notices'
    $active = $job
    $null = & $bridge submit -Approval $grant -CodexPath $worker -Text 'start'
    $null = Wait-Command $job $job 'streaming'
    $redirect = "Change direction`n新しい方針 🐈"
    $steer = New-TestControl $job steer ('2' * 32) $redirect
    Assert-Denied { & $bridge steer -Approval $steer -Text 'changed' } 'control differs'
    $null = & $bridge steer -Approval $steer -Text $redirect
    $null = Wait-Command $job $steer.id 'streaming'
    $follow = New-TestControl $job follow ('3' * 32) 'then summarize'
    $null = & $bridge follow -Approval $follow -Text 'then summarize'
    $null = Wait-Command $job $follow.id 'accepted'
    $close = New-TestControl $job close ('4' * 32) ''
    $null = & $bridge close -Approval $close
    New-Item release -ItemType File | Out-Null
    $null = & $bridge watch -Job $job
    $history = & $bridge dialog -Job $job | ConvertFrom-Json
    if ($history.commands[0].status -ne 'interrupted' -or $history.commands[1].reply -ne 'redirected' -or
        $history.commands[2].reply -ne 'summary' -or $history.commands[3].reply -ne 'closed') {
        throw 'Unexpected dialog history.'
    }
    $grant = New-TestGrant $server $next 'continue'
    $grant.interactive = $true
    $grant.continue_from = $job
    $grant.codex_sha256 = $notificationHash
    $active = $next
    $null = & $bridge submit -Approval $grant -CodexPath $worker -Text 'continue'
    if ((Wait-Command $next $next 'answered').reply -ne 'continued') { throw 'Lost continuation.' }
    $null = & $bridge close -Approval (New-TestControl $next close ('4' * 32) '')
    $null = & $bridge watch -Job $next
    $active = $null
    foreach ($completed in $next,$job) {
        $history = & $bridge dialog -Job $completed | ConvertFrom-Json
        foreach ($item in $history.commands) { & $bridge dialog-ack -Job $completed -Id $item.id }
        $limit = [DateTimeOffset]::UtcNow.AddSeconds(8)
        do {
            $result = & $bridge receive -Job $completed -Event finished | ConvertFrom-Json
            $delivery = ($result.events | Where-Object kind -CEQ finished).delivery
            if ($delivery -notin 'pending','sending') { break }
            Start-Sleep -Milliseconds 50
        } while ([DateTimeOffset]::UtcNow -lt $limit)
        if ($delivery -ne 'accepted') {
            throw 'Missing background completion notice.'
        }
        & $bridge ack -Job $completed -Event finished
        & $bridge remove -Job $completed
    }
    if ((& $bridge pending) -cne '[]') { throw 'Unexpected pending entries.' }
    if ($env:ORCHESTRATOR_AUTH -cne 'untrusted' -or $env:ORCHESTRATOR_CONTROL -cne 'untrusted' -or
        $env:ORCHESTRATOR_CODEX -cne 'ignored') { throw 'Lead environment changed.' }
    Add-Content -LiteralPath 'bin/windows-x64/orchestrator.exe' -Value 'tampered'
    Assert-Denied { & $bridge probe } 'checksum mismatch'
    'PASS relocated Rust bridge, approvals, callback verification, dialog, continuation and cleanup'
} finally {
    try {
        if ($active) {
            try { & $bridge cancel -Job $active } catch { Write-Warning $_ }
        }
    } finally {
        Pop-Location
        foreach ($key in $saved.Keys) { [Environment]::SetEnvironmentVariable($key, $saved[$key]) }
        if ((Resolve-Path -LiteralPath $scratch).Path -cne $scratch -or
            (Split-Path $scratch -Leaf) -notlike "Rust bridge $unique *") { throw 'Unexpected test directory.' }
        Remove-Item -LiteralPath $scratch -Recurse -Force
    }
}
