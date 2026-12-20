#Requires -Version 7.3
# Real Core and workers, with a private fake queue. Run in a fresh pwsh process.
$ErrorActionPreference = 'Stop'
$id = [guid]::NewGuid()
$scratch = [IO.Directory]::CreateTempSubdirectory("callback-$id-").FullName
$root = Split-Path $PSScriptRoot
$script = "$scratch/scripts/desktop-job.ps1"
$hc = "$scratch/bin/windows-x64/hc.exe"
$env:CODEX_INTERNAL_ORIGINATOR_OVERRIDE = 'Codex Desktop'
$env:CODEX_THREAD_ID = $id.ToString('D')
$env:HC_SESSION = 'orchestrator-' + $id.ToString('N')
Remove-Item Env:HC_SOCKET,Env:HC_TERMINAL_ID -ErrorAction SilentlyContinue
$env:XDG_STATE_HOME = "$scratch/state"
$env:XDG_CONFIG_HOME = "$scratch/config"
$env:XDG_DATA_HOME = "$scratch/data"
$env:PATH = $scratch

function Test-ReplyBudget {
    # Exercise the CLI wait calculation without contacting a live lead or sleeping for minutes.
    $ast = (Get-Command "$root/scripts/send-reply.ps1").ScriptBlock.Ast
    $timer = $ast.Find({ param($node)
        $node -is [Management.Automation.Language.FunctionDefinitionAst] -and
            $node.Name -eq 'Get-RemainingMilliseconds'
    }, $false).Body.GetScriptBlock()
    foreach ($seconds in 120, 180, 480) {
        $Deadline = [DateTimeOffset]::UtcNow.AddSeconds($seconds)
        $wait = & $timer
        $left = ($Deadline - [DateTimeOffset]::UtcNow).TotalMilliseconds
        if ($wait -lt [Math]::Floor($left) -or $wait -gt 1000 * $seconds) {
            throw "CLI reply wait $wait ms does not match the $seconds second budget."
        }
    }
    'PASS CLI reply budgets'
}

function Test-Delivery($expected,$body,$seconds=35,$jobClass) {
    $job = [guid]::NewGuid().ToString('N')
    $params = @{
        Job=$job; Program=(Resolve-Path "$PSHOME/pwsh.exe").Path
        WorkerArgs=@('-NoProfile','-NonInteractive','-Command',$body)
        Deadline=[DateTimeOffset]::UtcNow.AddSeconds($seconds)
    }
    if ($jobClass) { $params.JobClass = $jobClass }
    $launch = & $script @params
    if ($launch.job -cne $job -or $launch.thread -cne $env:CODEX_THREAD_ID) { throw 'Wrong launch.' }
    try { & $script @params; throw 'Duplicate accepted.' }
    catch { if ($_.Exception.Message -notmatch 'already exists') { throw } }
    $null = & $hc wait --json --timeout 40 $launch.supervisor
    $result = & $script -Receive -Job $job
    if ($result.state -ne 'finished' -or $result.supervisorExit -ne 0 -or
        $result.workerState -ne 'finished' -or $result.receipt -notmatch "EVENT $expected ") {
        throw ($result | ConvertTo-Json -Depth 5)
    }
    $calls = @(Get-Content "$scratch/calls.jsonl" | ConvertFrom-Json | Where-Object { $_.message -match $job })
    if ($calls.Count -ne 1 -or $calls[0].thread -cne $env:CODEX_THREAD_ID -or
        $calls[0].message -notmatch "job $job $expected\." -or $calls[0].message -match 'SECRET') {
        throw "Unexpected delivery: $($calls | ConvertTo-Json)"
    }
    & $script -Receive -Job $job -Remove
    "PASS $expected"
}

function Test-DeadlineRejected($seconds, $limit, $jobClass) {
    $params = @{
        Job=[guid]::NewGuid().ToString('N'); Program=(Resolve-Path "$PSHOME/pwsh.exe").Path
        WorkerArgs=@('-NoProfile','-Command','exit 0')
        Deadline=[DateTimeOffset]::UtcNow.AddSeconds($seconds)
    }
    if ($jobClass) { $params.JobClass = $jobClass }
    try { & $script @params; throw "Accepted invalid deadline of $seconds seconds." }
    catch { if ($_.Exception.Message -ne "Expected the original deadline within $limit seconds.") { throw } }
    "PASS rejected $seconds seconds with $limit second limit"
}

try {
    Test-ReplyBudget
    Copy-Item -LiteralPath "$root/scripts","$root/bin" -Destination $scratch -Recurse
    @'
if ($args[0] -ne 'queue') { throw 'Unexpected command' }
if ($args[1] -eq '--help') { '--resume'; exit 0 }
if ($args[1] -ne '--thread' -or $args[3] -ne '--message' -or $args[5] -ne '--resume' -or $args.Count -ne 6) {
    throw 'Unexpected queue arguments'
}
@{thread=$args[2];message=$args[4]} | ConvertTo-Json -Compress | Add-Content "$PSScriptRoot/calls.jsonl"
exit 0
'@ | Set-Content "$scratch/codex.ps1"
    if ((Get-Command codex).Source -ne "$scratch\codex.ps1") { throw 'Real queue must be unreachable.' }
    Test-DeadlineRejected -1 150
    Test-DeadlineRejected 170 150
    Test-DeadlineRejected 200 180 Complex
    Test-DeadlineRejected 500 480 Difficult
    Test-Delivery finished 'exit 0' 180 Complex
    Test-Delivery finished 'exit 0' 480 Difficult
    Test-Delivery finished 'Write-Output "result SECRET"'
    Test-Delivery blocked 'Write-Output ''{"type":"text","part":{"text":"BLOCKED: SECRET"}}'''
    Test-Delivery blocked 'Write-Output "BLOCKED: SECRET"; Start-Sleep -Seconds 6; exit 4'
    Test-Delivery failed 'exit 9'
    Test-Delivery timed-out 'Start-Sleep -Seconds 30' 5
} finally {
    if (Test-Path -LiteralPath $hc) {
        $status = & $hc server --json status 2>$null | ConvertFrom-Json
        if (!$LASTEXITCODE) {
            $owned = Get-Process -Id $status.pid
            if ($owned.Path -ne (Resolve-Path $hc).Path) { throw 'Unexpected core.' }
            $null = & $hc server --json stop
            if (!$owned.WaitForExit(5000)) { throw 'Could not stop test core.' }
        }
    }
    if ((Resolve-Path -LiteralPath $scratch).Path -eq $scratch -and (Split-Path $scratch -Leaf) -like "callback-$id-*") {
        Remove-Item -LiteralPath $scratch -Recurse -Force
    }
}
