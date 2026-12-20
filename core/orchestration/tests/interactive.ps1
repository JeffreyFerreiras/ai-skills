#Requires -Version 7.3
# From the repository root, run in a dedicated pwsh -NoProfile process.
$ErrorActionPreference='Stop'
if (!$env:ORCHESTRATOR_BENCHMARK_BASELINE) {throw 'Historical comparison only. Specify an archived baseline.'}
$legacy=(Resolve-Path -LiteralPath $env:ORCHESTRATOR_BENCHMARK_BASELINE).Path
$id=[guid]::NewGuid().ToString('N')
$target=(Resolve-Path 'core/orchestration/target').Path
$scratch=(New-Item -ItemType Directory "$target/interactive-$id").FullName
$env:TMP=$env:TEMP=$scratch
$env:XDG_CONFIG_HOME="$scratch/config"
$env:XDG_STATE_HOME="$scratch/state"
$env:XDG_DATA_HOME="$scratch/data"
$env:HC_SESSION="test-$id"
Remove-Item Env:HC_SOCKET,Env:HC_TERMINAL_ID,Env:CODEX_THREAD_ID -ErrorAction SilentlyContinue
$shell=(Resolve-Path "$PSHOME/pwsh.exe").Path
$env:PATH="$env:SystemRoot\System32;$env:SystemRoot"
Copy-Item -LiteralPath "$legacy/bin","$legacy/scripts" -Destination $scratch -Recurse
Push-Location -LiteralPath $scratch
$hc=(Resolve-Path bin/windows-x64/hc.exe).Path
$reply=(Resolve-Path scripts/send-reply.ps1).Path
function Invoke-Core { $r=& $hc @args; if ($LASTEXITCODE -ne 0) { throw "Core error $args $r" }; $r | ConvertFrom-Json }
function Read-Term($addr) { (Invoke-Core read --json --lines 100 $addr).text.Trim() }
function Wait-Screen($addr,$regex) {
    $end=[DateTimeOffset]::UtcNow.AddSeconds(7)
    do {
        $text=Read-Term $addr
        if ($text -match $regex) {return}
        Start-Sleep -Milliseconds 250
    } while ([DateTimeOffset]::UtcNow -lt $end)
    throw "Screen $addr missing pattern $regex; screen=$text"
}
$leadbody=@'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
function Set-Status($state) {
    $e=[char]27
    [Console]::Out.Write("$e]7501;state=$state`:app=codex$e\")
    [Console]::Out.Flush()
}
Set-Status 'idle'
while ($true) {
    [Console]::WriteLine('› Ask Codex to do anything')
    $inputline = [Console]::ReadLine()
    if ($null -eq $inputline -or $inputline -eq 'end') { break }
    Set-Status 'working'
    if ($inputline -match 'RESULT ([a-f0-9]{32}) report-ok') {
        [Console]::WriteLine("• ACK $($Matches[1])")
    } elseif ($inputline -match 'steer-one') { [Console]::WriteLine('STEERED') }
    Set-Status 'done'
}
'@
$workerbody=@'
param($reply,$lead,$id)
$ErrorActionPreference='Stop'
1..2 | ForEach-Object {
    $r=& $reply -Lead $lead -Id $id -Report report-ok -Deadline ([DateTimeOffset]::UtcNow.AddSeconds(12))
    "CONFIRMED $($r.Ack) ATTEMPTS $($r.Attempts)"
}
'@
$leadbody | Set-Content lead.ps1
$workerbody | Set-Content worker.ps1
try {
    $lead=(Invoke-Core run --json --bg --no-parent --no-notify --cwd $scratch -- $shell -NoProfile -NonInteractive -File "$scratch/lead.ps1").address
    Wait-Screen $lead 'Ask Codex'
    $l=Invoke-Core get --json $lead
    $l.status | ConvertTo-Json -Compress
    if ($l.status.state -ne 'idle' -or $l.status.app -ne 'codex') {throw 'Bad OSC'}
    $view=(Invoke-Core run --json --bg --no-parent --no-notify --cwd $scratch -- $hc attach $lead).address
    Wait-Screen $view 'Ask Codex'
    $null=Invoke-Core send --json $view 'steer-one'
    Wait-Screen $lead STEERED
    Wait-Screen $view STEERED
    $child=(Invoke-Core run --json --bg --parent $lead --no-notify --cwd $scratch -- $shell -NoProfile -NonInteractive -File "$scratch/worker.ps1" $reply $lead $id).address
    $null=Invoke-Core wait --json --timeout 20 $child
    $workerText=Read-Term $child
    $workerText
    $leadText=Read-Term $lead
    $leadText
    if ((Invoke-Core get --json $child).exit_code -ne 0 -or $workerText -notmatch 'CONFIRMED True ATTEMPTS 1' -or $workerText -notmatch 'CONFIRMED True ATTEMPTS 0' -or ([regex]::Matches($leadText,"• ACK $id")).Count -ne 1) { throw 'Missing ACK or duplicate' }
    $null=Invoke-Core send --json $lead 'end'
    foreach ($t in $child,$lead,$view) {
        $null=Invoke-Core wait --json --timeout 3 $t
        if ((Invoke-Core get --json $t).state -ne 'finished') { throw "Unexpected live terminal $t" }
        $null=Invoke-Core rm --json $t
    }
    if ((Invoke-Core ls --json --all).terminals.Count) { throw 'Terminals remain' }
    'PASS synthetic lead, real attachment, steering, ACK and duplicate suppression'
} finally {
    $status=Invoke-Core server --json status
    $owned=Get-Process -Id $status.pid
    if ($owned.Path -ne $hc -or $env:HC_SESSION -cne "test-$id") { throw 'Cannot verify owner' }
    $null=Invoke-Core server --json stop
    if (!$owned.WaitForExit(5000)) {throw 'Core not stopped'}
    Pop-Location
    $resolved=(Resolve-Path -LiteralPath $scratch).Path
    if ($resolved -cne (Join-Path $target "interactive-$id")) {throw 'Unverified scratch path'}
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
