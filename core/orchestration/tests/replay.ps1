#Requires -Version 7.3
# Offline replay only. The six lines come from example benchmark --live.
param([Parameter(Mandatory)][string]$File)
$ErrorActionPreference='Stop'
$rows=@(Get-Content -LiteralPath $File | ConvertFrom-Json)
if ($rows.Count -ne 6) {throw 'Expected six captures'}
$backends=@('rust')
if ($env:ORCHESTRATOR_BENCHMARK_BASELINE) { $backends+='herdr','herdr-direct' }
$cases='done','blocked','hold'
for ($i=0; $i -lt $rows.Count; $i++) {
    $row=$rows[$i]
    $case=$cases[$i%3]
    if ($row.trial -ne $i+1 -or !$row.live -or $row.case -cne $case -or
        ($case -eq 'done' -and $row.reply -cne 'BOXES-12') -or
        ($case -ne 'done' -and $row.reply -cnotmatch '^BLOCKED: [^\r\n]{1,159}$')) {
        throw 'Invalid synthetic capture'
    }
    for ($j=0; $j -lt $backends.Count; $j++) {
        $backend=$backends[($i+$j)%$backends.Count]
        $out=& ./target/release/examples/acceptance.exe trial $backend $case $row.trial $row.reply
        if ($LASTEXITCODE) {throw "Replay failed for $backend/$case"}
        $out
    }
}
