#Requires -Version 7.3
# From the repository root, run in a dedicated pwsh -NoProfile process.
param([switch]$Packaged)
$ErrorActionPreference = 'Stop'
$src = (Resolve-Path 'core/orchestration/target/release').Path
$legacy = if ($env:ORCHESTRATOR_BENCHMARK_BASELINE) { (Resolve-Path -LiteralPath $env:ORCHESTRATOR_BENCHMARK_BASELINE).Path }
$id = [guid]::NewGuid()
$target=(Resolve-Path 'core/orchestration/target').Path
$image = if ($Packaged) {
    $version=(Select-String -LiteralPath 'core/orchestration/Cargo.toml' -Pattern '^version = "([^"]+)"').Matches[0].Groups[1].Value
    (Resolve-Path "$target/package/orchestrator-$version-windows-x64/orchestrator.exe").Path
} else { "$src/orchestrator.exe" }
$scratch= (New-Item -ItemType Directory "$target/测试 São $id").FullName
$env:TMP=$env:TEMP=$scratch
$shell = (Resolve-Path "$PSHOME/pwsh.exe").Path
$engine = "$scratch\orchestrator.exe"
$fixture = "$scratch\fixture.exe"
Copy-Item -LiteralPath $image -Destination $engine
Copy-Item -LiteralPath "$src/examples/benchmark.exe" -Destination $fixture
$images = Get-FileHash $engine,$fixture
$images.Hash
$fixtureHash = $images[1].Hash.ToLowerInvariant()
Push-Location -LiteralPath $scratch
$env:CODEX_THREAD_ID = $id.ToString('D')
$env:CODEX_INTERNAL_ORIGINATOR_OVERRIDE = 'Codex Desktop'
$env:HC_SESSION = 'orchestrator-' + $id.ToString('N')
Remove-Item Env:HC_TERMINAL_ID,Env:HC_SOCKET,Env:ORCHESTRATOR_CODEX -ErrorAction SilentlyContinue
$env:ORCHESTRATOR_STATE = "$scratch\rust-state"
$env:XDG_STATE_HOME = "$scratch\state"
$env:XDG_CONFIG_HOME = "$scratch\config"
$env:XDG_DATA_HOME = "$scratch\data"
$env:LOCALAPPDATA=$env:USERPROFILE=$env:APPDATA=$scratch
$originalPath=$env:PATH
$env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
function New-Packet {
    @{job=[guid]::NewGuid().ToString('N'); harness='opencode'; model='opencode-go/glm-5.4'; effort='max'; program=$fixture; prompt='synthetic'; notify=$false; deadline_ms=[DateTimeOffset]::UtcNow.AddSeconds(45).ToUnixTimeMilliseconds()}
}
function Invoke-Fixture($packet, $operation) {
    # Only this fixture is pinned. Missing images use placeholders for preflight.
    $promptHash = [Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($packet.prompt))
    $env:ORCHESTRATOR_AUTH = @{
        protocol=1; thread=$env:CODEX_THREAD_ID; workspace=$scratch; program=$packet.program
        sha256=if ($packet.program -ceq $fixture) { $fixtureHash } else { '0'*64 }
        model=$packet.model; effort=$packet.effort; harness=$packet.harness
        permissions='restricted'; billing='included'; concurrency=4; writes=@(); retry_of=$null; no_effects=$false
        job=$packet.job; deadline_ms=$packet.deadline_ms; prompt_sha256=[Convert]::ToHexString($promptHash).ToLowerInvariant()
        codex_sha256=if ($packet.notify) { $fixtureHash } else { $null }
    } | ConvertTo-Json -Compress
    try { $packet | ConvertTo-Json -Compress | & $engine $operation 2>&1 }
    finally { Remove-Item Env:ORCHESTRATOR_AUTH }
}
function Get-Now { [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() }
function Assert-True($ok,$why) { if (!$ok) { throw $why } }
function Invoke-Rust { $r = & $engine @args; Assert-True ($LASTEXITCODE -eq 0) "Rust failure $args"; if ($r) { $r | ConvertFrom-Json } }
function Invoke-Core { $r = & $hc @args; Assert-True ($LASTEXITCODE -eq 0) "Core failure $args"; $r | ConvertFrom-Json }
function Test-Receipt($job,$state) {
    $r = Invoke-Rust receive $job
    $r | ConvertTo-Json -Compress -Depth 6
    Assert-True ($r.owner -ceq $env:CODEX_THREAD_ID -and $r.state -ceq $state -and $r.events.Count -eq 1 -and $r.session -eq 'bench') 'Rust receipt mismatch'
    if ($state -eq 'finished') { Assert-True ($r.report -ceq 'BOXES-12') 'Wrong Rust answer' }
    Invoke-Rust ack $job $r.events[0].kind
    Assert-True ((Invoke-Rust receive $job).events[0].ack -gt 0) 'Missing ack'
    Assert-True (!(Invoke-Rust pending)) 'Still pending'
    foreach ($attempt in 1..2) {
        Invoke-Rust remove $job
        $remaining = & $engine receive $job 2>$null
        Assert-True ($LASTEXITCODE -ne 0 -and !$remaining) "Payload survived removal $attempt"
        Assert-True (!(Invoke-Rust pending)) 'Unexpected pending job after removal'
    }
}
function Start-HerdrJob($body) {
    $job=[guid]::NewGuid().ToString('N')
    & $runner -Job $job -Program $shell -WorkerArgs @('-NoProfile','-NonInteractive','-Command',$body) -Deadline ([DateTimeOffset]::UtcNow.AddSeconds(40))
}
function Test-HerdrJob($launch,$answer) {
    $null=Invoke-Core wait --json --timeout 42 $launch.supervisor
    $r=& $runner -Receive -Job $launch.job
    $r | Select-Object job,created,workerCreated,finished,receipt,exitCode,workerState | ConvertTo-Json -Compress
    Assert-True ($r.workerState -eq 'finished' -and $r.exitCode -eq 0 -and $r.supervisorExit -eq 0 -and $r.receipt -match 'EVENT finished ' -and $r.report.text.Trim() -ceq $answer) 'Herdr receipt mismatch'
    Assert-True ($r.created -eq $launch.created -and $r.supervisor -ceq $launch.supervisor -and $r.core -ceq $launch.core) 'Backend identity changed'
    & $runner -Receive -Job $launch.job -Remove
}
try {
    & $engine probe
    'done' | Set-Content case -NoNewline
    $p = New-Packet
    $p.program = "$scratch\missing.exe"
    $err = Invoke-Fixture $p submit
    "missing worker exit=$LASTEXITCODE $err"
    Assert-True ($LASTEXITCODE -ne 0 -and "$err" -ceq 'missing_worker: missing worker executable' -and !(Test-Path started)) 'Missing worker diagnostic'
    $p=New-Packet
    $p.notify=$true
    $err = Invoke-Fixture $p submit
    "missing queue exit=$LASTEXITCODE $err"
    Assert-True ($LASTEXITCODE -ne 0 -and "$err" -ceq 'missing_cli: missing trusted Codex executable' -and !(Test-Path started)) 'Missing queue diagnostic'
    $p=New-Packet
    $null=Invoke-Fixture $p run
    Assert-True ($LASTEXITCODE -eq 0) 'Run failed'
    Test-Receipt $p.job 'finished'
    Get-ChildItem -LiteralPath $env:ORCHESTRATOR_STATE | Select-Object Name,Length | ConvertTo-Json -Compress
    $env:PATH=$originalPath
    $p=New-Packet
    $null=Invoke-Fixture $p run
    Assert-True ($LASTEXITCODE -eq 0) 'Installed PATH run failed'
    Test-Receipt $p.job 'finished'
    if (!$legacy) { 'PASS portable Rust job lifecycle, preflight and cleanup'; return }
    Copy-Item -LiteralPath "$legacy/scripts","$legacy/bin" -Destination $scratch -Recurse
    $hc=(Resolve-Path 'bin/windows-x64/hc.exe').Path
    $runner=(Resolve-Path 'scripts/desktop-job.ps1').Path
    $env:PATH=$scratch
    @'
if ($args[0] -ne 'queue') { throw 'Unexpected command' }
if ($args[1] -eq '--help') { '--resume'; exit 0 }
if ($args[1] -ne '--thread' -or $args[3] -ne '--message' -or $args[5] -ne '--resume' -or $args.Count -ne 6) { throw 'Unexpected arguments' }
@{thread=$args[2];message=$args[4]} | ConvertTo-Json -Compress | Add-Content "$PSScriptRoot/calls.jsonl"
exit 0
'@ | Set-Content ./codex.ps1
    Assert-True ((Get-Command codex).Source -eq "$scratch\codex.ps1") 'Unisolated queue'
    $old = Start-HerdrJob 'Add-Content old-start "old"; while (!(Test-Path release)){ Start-Sleep -Milliseconds 100 }; "old-done"'
    $until=(Get-Now)+12000
    while (!(Test-Path old-start) -and (Get-Now) -lt $until) { Start-Sleep -Milliseconds 100 }
    Assert-True ((Test-Path old-start) -and (& $runner -Receive -Job $old.job).workerState -eq 'live') 'Old job not running'
    'hold' | Set-Content case -NoNewline
    $p=New-Packet
    $p.notify=$true
    $env:CODEX_THREAD_ID | Set-Content owner -NoNewline
    $p.job | Set-Content job -NoNewline
    $env:ORCHESTRATOR_CODEX=$fixture
    $receipt=Invoke-Fixture $p submit
    Assert-True ($LASTEXITCODE -eq 0) 'Submit failed'
    Remove-Item Env:ORCHESTRATOR_CODEX
    "submit=$receipt"
    $until=(Get-Now)+6500
    do { $running=Invoke-Rust receive $p.job; if ($running.events.Count -gt 0) { break }; Start-Sleep -Milliseconds 75 } while ((Get-Now) -lt $until)
    Assert-True (!$running.settled -and $running.events[0].kind -eq 'blocked') 'Rust not live'
    $next=Start-HerdrJob 'Add-Content new-start "new"; "new-done"'
    $after=Invoke-Rust receive $p.job
    "rollback time=$(Get-Now) new Herdr launch=$($next.created) rust job=$($p.job) settled=$($after.settled) legacy worker=$((& $runner -Receive -Job $old.job).workerState)"
    Assert-True (!$after.settled -and $next.created -gt $running.created) 'Rust ended before switch'
    'yes' | Set-Content release
    Test-HerdrJob $old 'old-done'
    Test-HerdrJob $next 'new-done'
    # A live blocked event precedes worker exit. Wait for settlement before ack
    # or removing the scratch directory containing the live SQLite journal.
    $until=(Get-Now)+8000
    do {
        $final=Invoke-Rust receive $p.job
        if ($final.settled -and $final.events.Count -eq 1 -and $final.events[0].delivery -eq 'accepted') {break}
        Start-Sleep -Milliseconds 75
    } while ((Get-Now) -lt $until)
    Assert-True ($final.settled -and $final.code -eq 0) 'Unsettled Rust worker'
    Assert-True ($final.events.Count -eq 1 -and $final.events[0].delivery -eq 'accepted') 'Notice not accepted'
    Test-Receipt $p.job 'blocked'
    $calls=@(Get-Content calls.jsonl | ConvertFrom-Json)
    $calls | ConvertTo-Json -Compress
    Assert-True ($calls.Count -eq 2 -and @($calls | Where-Object thread -ceq $env:CODEX_THREAD_ID).Count -eq 2 -and @($calls | Where-Object message -Match $old.job).Count -eq 1 -and @($calls | Where-Object message -Match $next.job).Count -eq 1) 'Queue mismatch'
    Assert-True (@(Get-Content old-start).Count -eq 1 -and @(Get-Content new-start).Count -eq 1 -and !(Invoke-Core ls --json --all).terminals.Count) 'Bad invocation count'
    'PASS manual routing + rollback'
} finally {
    if ($hc) {
        $status=Invoke-Core server --json status
        $owned=Get-Process -Id $status.pid
        Assert-True ($owned.Path -eq $hc -and $env:HC_SESSION -ceq ('orchestrator-'+$id.ToString('N'))) 'Cannot verify owner'
        $null=Invoke-Core server --json stop
        Assert-True ($owned.WaitForExit(5000)) 'Test core did not stop'
    }
    Pop-Location
    $resolved=(Resolve-Path -LiteralPath $scratch).Path
    if ($resolved -cne (Join-Path $target "测试 São $id")) {throw 'Unverified scratch path'}
    if (!$receipt -or $final.settled) {
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}
