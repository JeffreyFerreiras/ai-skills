#Requires -Version 7.3
# Supplemental launch comparison. Reuse one shell, one server and one SQLite journal.
# Run from core/orchestration in a dedicated pwsh process. No model or Desktop messages.
param([ValidateRange(1,100)][int]$Rounds=30)
$ErrorActionPreference='Stop'
if (!$env:ORCHESTRATOR_BENCHMARK_BASELINE) {throw 'Historical comparison only. Specify an archived baseline.'}
$legacy=(Resolve-Path -LiteralPath $env:ORCHESTRATOR_BENCHMARK_BASELINE).Path
$engine=(Resolve-Path target/release/orchestrator.exe).Path
$driver=(Resolve-Path target/release/examples/acceptance.exe).Path
$driverHash=(Get-FileHash -LiteralPath $driver).Hash.ToLowerInvariant()
$promptHash=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes('fixture'))).ToLowerInvariant()
$runner="$legacy/scripts/desktop-job.ps1"
$target=(Resolve-Path target).Path
$id=[guid]::NewGuid()
$root=(New-Item -ItemType Directory (Join-Path $target "warm-$id")).FullName
$env:HC_SESSION='orchestrator-'+$id.ToString('N')
$env:CODEX_THREAD_ID=$id.ToString('D')
$env:CODEX_INTERNAL_ORIGINATOR_OVERRIDE='Codex Desktop'
Remove-Item Env:HC_SOCKET,Env:HC_TERMINAL_ID -ErrorAction SilentlyContinue
$env:ORCHESTRATOR_CODEX=$driver
$env:ORCHESTRATOR_STATE="$root/journal"
$env:XDG_STATE_HOME="$root/state"
$env:XDG_CONFIG_HOME="$root/config"
$env:XDG_DATA_HOME="$root/data"
$env:PATH=$root
Push-Location -LiteralPath $root
$since=[DateTime]::UtcNow
$binding=& "$legacy/scripts/start-desktop-herdr.ps1" | ConvertFrom-Json
function Read-Session {
    $result=& $binding.hc @args
    if ($LASTEXITCODE) {throw 'Core failed'}
    $result | ConvertFrom-Json
}
function Get-Millis([long]$ticks) {
    [Math]::Round($ticks*1000.0/[Diagnostics.Stopwatch]::Frequency,3)
}
try {
    if ($binding.session -cne $env:HC_SESSION) {throw 'Session mismatch'}
    $null=New-Item -ItemType Directory shim,direct
    Copy-Item -LiteralPath $driver -Destination 'direct/codex.exe'
    @'
& (Get-Content -Raw -LiteralPath "$PSScriptRoot/../driver") @args
exit $LASTEXITCODE
'@ | Set-Content -LiteralPath shim/codex.ps1
    $driver | Set-Content driver -NoNewline
    'done' | Set-Content case -NoNewline
    $env:CODEX_THREAD_ID | Set-Content owner -NoNewline
    $paths=@('rust','herdr','herdr-direct')
    # Round zero primes each path and stays in the raw log.
    for ($r=0; $r -le $Rounds; ++$r) {
        foreach ($k in 0..2) {
            $path=$paths[($r+$k)%3]
            $job=[guid]::NewGuid().ToString('N')
            $job | Set-Content job -NoNewline
            [IO.File]::WriteAllText("$root/received",'')
            $deadline=[DateTimeOffset]::UtcNow.AddSeconds(20)
            if ($path -eq 'rust') {
                $packet=@{job=$job;harness='opencode';program=$driver;model='opencode-go/glm-5.4';effort='max'
                    prompt='fixture';notify=$true;deadline_ms=$deadline.ToUnixTimeMilliseconds()}
                $request=$packet | ConvertTo-Json -Compress
                $env:ORCHESTRATOR_AUTH=@{
                    protocol=1; thread=$env:CODEX_THREAD_ID; workspace=$root; program=$driver; sha256=$driverHash
                    model=$packet.model; effort=$packet.effort; harness=$packet.harness
                    permissions='restricted'; billing='included'; concurrency=4; writes=@(); retry_of=$null; no_effects=$false
                    job=$job; deadline_ms=$packet.deadline_ms; prompt_sha256=$promptHash; codex_sha256=$driverHash
                } | ConvertTo-Json -Compress
                $start=[Diagnostics.Stopwatch]::GetTimestamp()
                $result=$request | & $engine run | ConvertFrom-Json
                Remove-Item Env:ORCHESTRATOR_AUTH
                if ($LASTEXITCODE -or $result.state -ne 'finished' -or $result.events[0].delivery -ne 'accepted') {throw 'Rust result'}
                & $engine ack $job finished
                if ($LASTEXITCODE) {throw 'Rust ack'}
            } else {
                $shim=if ($path -eq 'herdr') {'shim'} else {'direct'}
                $env:PATH=Join-Path $root $shim
                $exe=if ($shim -eq 'shim') {'codex.ps1'} else {'codex.exe'}
                if ((Get-Command codex).Source -ine (Join-Path $env:PATH $exe)) {throw 'Unsafe receiver'}
                $worker=@('run','--standalone','--agent','build','--format','json','--model','opencode-go/glm-5.4#max','fixture')
                $start=[Diagnostics.Stopwatch]::GetTimestamp()
                $launch=& $runner -Job $job -Program $driver -WorkerArgs $worker -Deadline $deadline
                if ($launch.core -cne $binding.core_id) {throw 'Different core'}
                $null=Read-Session wait --json --timeout 30 $launch.supervisor
                $report=& $runner -Job $job -Receive
                if ($report.exitCode -ne 0 -or $report.supervisorExit -ne 0 -or $report.receipt -notmatch 'QUEUE_EXIT=0') {throw 'Herdr result'}
                $null=& $runner -Job $job -Receive -Remove
            }
            $seen=@(Get-Content -LiteralPath received)
            if ($seen.Count -ne 1 -or $seen[0] -notmatch '^([0-9]+) finished$') {throw 'Missing or duplicate notification'}
            $received=[long]$Matches[1]
            $entered=[long](Get-Content started -Raw)
            $exited=[long](Get-Content exiting -Raw)
            if ($entered -lt $start -or $received -lt $exited -or $exited -lt $entered) {throw 'Invalid marker order'}
            [ordered]@{round=$r;backend=$path;launch_ms=(Get-Millis ($entered-$start))
                callback_ms=(Get-Millis ($received-$exited));notices=1} | ConvertTo-Json -Compress
        }
    }
} finally {
    $status=Read-Session server --json status
    $owner=Get-Process -Id $status.pid
    if ($status.core.id -cne $binding.core_id -or $owner.Path -ine $binding.hc -or
        $owner.StartTime.ToUniversalTime() -lt $since -or $status.live) {throw 'Unverified or busy core'}
    $null=Read-Session server --json stop
    if (!$owner.WaitForExit(5000)) {throw 'Core did not exit'}
    Pop-Location
    if ((Resolve-Path -LiteralPath $root).Path -cne (Join-Path $target "warm-$id")) {throw 'Unexpected scratch path'}
    Remove-Item -LiteralPath $root -Recurse -Force
}
