#Requires -Version 7.3
[CmdletBinding(DefaultParameterSetName='Start')]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{32}$')][string]$Job,
    [Parameter(Mandatory,ParameterSetName='Start')][string]$Program,
    [Parameter(Mandatory,ParameterSetName='Start')][string[]]$WorkerArgs,
    [Parameter(Mandatory,ParameterSetName='Start')][DateTimeOffset]$Deadline,
    [Parameter(ParameterSetName='Start')][ValidateSet('Routine','Complex','Difficult')][string]$JobClass = 'Routine',
    [Parameter(Mandatory,ParameterSetName='Receive')][switch]$Receive,
    [Parameter(ParameterSetName='Receive')][switch]$Remove
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandArgumentPassing = 'Standard'
$binding = & "$PSScriptRoot/start-desktop-herdr.ps1" | ConvertFrom-Json
$hc = $binding.hc
$watch = (Resolve-Path -LiteralPath "$PSScriptRoot/watch-desktop-job.ps1").Path
$previousSession = $env:HC_SESSION
$previousSocket = $env:HC_SOCKET

function Read-Core {
    $json = & $hc @args
    if ($LASTEXITCODE) { throw "Core command failed for job $Job." }
    $json | ConvertFrom-Json
}

function Find-Terminal([string]$label) {
    $matchesByJob = @((Read-Core ls --json --all --label "$label=$Job").terminals |
        Where-Object { $_.address })
    if ($matchesByJob.Count -gt 1) { throw "Ambiguous $label for $Job." }
    if (!$matchesByJob.Count) { return }
    $t = Read-Core get --json $matchesByJob[0].address
    if ($t.labels.$label -cne $Job -or !$t.created_ms -or $t.address -cne $matchesByJob[0].address) {
        throw 'Terminal identity changed.'
    }
    $t
}

try {
    $env:HC_SESSION = $binding.session
    Remove-Item Env:HC_SOCKET -ErrorAction SilentlyContinue
    $monitor = Find-Terminal watch
    $worker = Find-Terminal job
    if (!$Receive) {
        if ($monitor -or $worker) { throw "Job $Job already exists. Inspect it instead of relaunching." }
        if (![IO.Path]::IsPathFullyQualified($Program) -or $Program -notmatch '\.exe$' -or
            !(Test-Path -LiteralPath $Program -PathType Leaf)) { throw 'Supply an absolute worker executable.' }
        $seconds = ($Deadline - [DateTimeOffset]::UtcNow).TotalSeconds
        $limit = @{Routine=150; Complex=180; Difficult=480}[$JobClass]
        if ($seconds -le 0 -or $seconds -gt $limit) { throw "Expected the original deadline within $limit seconds." }
        $codex = (Get-Command codex -CommandType Application,ExternalScript | Select-Object -First 1).Source
        if ($codex -notmatch '\.(exe|ps1)$') { throw 'A local Codex executable or PowerShell launcher is required.' }
        $help = & $codex queue --help
        if ($LASTEXITCODE -or !($help -match '--resume')) { throw 'Codex queue --resume is unavailable.' }
        $request = @{
            job=$Job; thread=$binding.thread; core=$binding.core_id; deadline=$Deadline.ToUnixTimeMilliseconds()
            cwd=$PWD.Path; program=$Program; arguments=$WorkerArgs; codex=$codex
        } | ConvertTo-Json -Compress
        $shell = (Resolve-Path -LiteralPath "$PSHOME/pwsh.exe").Path
        [string[]]$command = @($shell,'-NoProfile','-NonInteractive','-File',$watch,'-Request',$request)
        $launch = Read-Core run --json --bg --no-parent --no-notify --name $Job --label "watch=$Job" --cwd $PWD.Path -- @command
        $monitor = Find-Terminal watch
        if (!$monitor -or $launch.address -cne $monitor.address -or
            ![Linq.Enumerable]::SequenceEqual[string]($command,[string[]]$monitor.argv)) {
            throw "Unconfirmed supervisor for $Job. Do not retry."
        }
        return [pscustomobject]@{job=$Job; thread=$binding.thread; core=$binding.core_id
            supervisor=$monitor.address; created=$monitor.created_ms; deadline=$Deadline.ToUnixTimeMilliseconds()}
    }

    if (!$monitor -or $monitor.argv[4] -ine $watch) { throw 'No matching Desktop supervisor.' }
    $record = $monitor.argv[-1] | ConvertFrom-Json
    if ($record.thread -cne $binding.thread -or $record.core -cne $binding.core_id -or $record.job -cne $Job) {
        throw 'Job belongs to another thread or core.'
    }
    if ($worker) {
        [string[]]$expected = @($record.program) + @($record.arguments)
        if ($worker.parent -cne $monitor.address -or $worker.created_ms -lt $monitor.created_ms -or
            $worker.cwd -ine $record.cwd -or ![Linq.Enumerable]::SequenceEqual[string]($expected,[string[]]$worker.argv)) {
            throw 'Worker identity mismatch.'
        }
    }
    if ($Remove) {
        if ($monitor.state -ne 'finished' -or ($worker -and $worker.state -ne 'finished')) {
            throw 'Only finished jobs can be removed.'
        }
        foreach ($t in @($worker,$monitor)) {
            if (!$t) { continue }
            $current = Read-Core get --json $t.address
            if ($current.created_ms -ne $t.created_ms -or $current.state -ne 'finished') { throw 'Terminal changed.' }
            $null = Read-Core rm --json $t.address
        }
        if ((Find-Terminal watch) -or (Find-Terminal job)) { throw 'Incomplete cleanup.' }
        return
    }
    [pscustomobject]@{
        job=$Job; thread=$binding.thread; core=$binding.core_id; deadline=$record.deadline
        supervisor=$monitor.address; created=$monitor.created_ms; state=$monitor.state; supervisorExit=$monitor.exit_code
        receipt=(Read-Core read --json --lines 100 $monitor.address).text.Trim()
        worker=$worker.address; workerCreated=$worker.created_ms; workerState=$worker.state
        status=$worker.status; exitCode=$worker.exit_code; finished=$worker.finished_ms
        report=if ($worker) { Read-Core read --json --lines 200 $worker.address }
    }
} finally {
    $env:HC_SESSION = $previousSession
    $env:HC_SOCKET = $previousSocket
}
