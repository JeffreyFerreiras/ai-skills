//! Exercise the shipped Desktop scripts in a fresh session with a local queue.
use serde_json::Value;
use std::{fs, path::Path, process::Command};

const SHIM: &str = r#"
& (Get-Content -Raw -LiteralPath "$PSScriptRoot/driver") @args
exit $LASTEXITCODE
"#;

const CONTROL: &str = r#"
$ErrorActionPreference='Stop'
$env:PATH=$PWD.Path
$job=$env:BENCH_JOB
$runner=Join-Path $env:BENCH_SKILL 'scripts/desktop-job.ps1'
$hc=(Resolve-Path -LiteralPath "$env:BENCH_SKILL/bin/windows-x64/hc.exe").Path
$session='orchestrator-' + ([guid]$env:CODEX_THREAD_ID).ToString('N')
$deadline=[DateTimeOffset]::FromUnixTimeMilliseconds([long]$env:BENCH_END)
$workerArgs=@('run','--standalone','--agent','build','--format','json','--model','opencode-go/glm-5.4#max','fixture')
if ($env:HC_SESSION -cne $session -or (Get-Command codex).Source -ne (Join-Path $PWD.Path $env:BENCH_SHIM)) {
    throw 'Unisolated benchmark'
}
function Read-Core {
    $json=& $hc @args
    if ($LASTEXITCODE) { throw "Core command failed: $($args[0])" }
    $json | ConvertFrom-Json
}

$before=[DateTime]::UtcNow
$launch=$null
try {
    $launch=& $runner -Job $job -Program $env:BENCH_DRIVER -WorkerArgs $workerArgs -Deadline $deadline
    if ($env:BENCH_CASE -eq 'cancel') {
        while (!(Test-Path -LiteralPath ./started)) {
            if ([DateTimeOffset]::UtcNow -ge $deadline) { throw 'Worker never started' }
            Start-Sleep -Milliseconds 5
        }
        $targets=@((Read-Core ls --json --all --label "job=$job").terminals)
        if ($targets.Count -ne 1) { throw 'Ambiguous cancellation target' }
        $worker=Read-Core get --json $targets[0].address
        [string[]]$expected=@($env:BENCH_DRIVER) + $workerArgs
        if ($worker.address -cne $targets[0].address -or $worker.labels.job -cne $job -or
            $worker.parent -cne $launch.supervisor -or $worker.created_ms -lt $launch.created -or
            $worker.cwd -ine $PWD.Path -or $worker.state -eq 'finished' -or
            ![Linq.Enumerable]::SequenceEqual[string]($expected,[string[]]$worker.argv)) {
            throw 'Cancellation target changed'
        }
        [IO.File]::WriteAllText((Join-Path $PWD.Path 'cancel_ticks'),[Diagnostics.Stopwatch]::GetTimestamp().ToString())
        $null=Read-Core kill --json $worker.address
    }
    $wait=[Math]::Max(1,[Math]::Ceiling(($deadline - [DateTimeOffset]::UtcNow).TotalSeconds)) + 20
    $null=Read-Core wait --json --timeout $wait $launch.supervisor
    $report=& $runner -Job $job -Receive
    $monitor=Read-Core get --json $launch.supervisor
    if ($report.core -cne $launch.core -or $monitor.created_ms -ne $launch.created -or
        $report.state -ne 'finished' -or $report.workerState -ne 'finished' -or
        ($worker -and ($report.worker -cne $worker.address -or $report.workerCreated -ne $worker.created_ms))) {
        throw 'Unconfirmed trial termination'
    }
    $events=[regex]::Matches($report.receipt,'EVENT ([a-z-]+) UTC_MS=(\d+)')
    $queues=[regex]::Matches($report.receipt,'QUEUE_EXIT=(-?\d+)')
    $core=Read-Core server --json status
    if ($core.core.id -cne $launch.core) { throw 'Trial core changed' }
    $bytes=Get-ChildItem -LiteralPath $env:XDG_STATE_HOME -Recurse -File -Force | Measure-Object Length -Sum
    [ordered]@{
        core_pid=$core.pid
        holder_pid=$core.holder.pid
        decision_utc_ms=if ($events.Count) { [long]$events[0].Groups[2].Value }
        event=if ($events.Count) { $events[0].Groups[1].Value }
        events=@(foreach ($e in $events) { $e.Groups[1].Value })
        receipt=if ($events.Count -eq 1 -and $queues.Count -eq 1 -and $queues[0].Groups[1].Value -eq '0') {
            'accepted'
        } else { 'unconfirmed' }
        queue_exit=if ($queues.Count) { [int]$queues[0].Groups[1].Value }
        worker_exit=$report.exitCode
        worker_finished_utc_ms=$report.finished
        supervisor_exit=$report.supervisorExit
        supervisor_finished_utc_ms=$monitor.finished_ms
        retained_bytes=[long]$bytes.Sum
    } | ConvertTo-Json -Compress
    $null=& $runner -Job $job -Receive -Remove
} finally {
    $status=& $hc server --json status 2>$null | ConvertFrom-Json
    if (!$LASTEXITCODE) {
        $server=Get-Process -Id $status.pid
        if ($server.Path -ine $hc -or $server.StartTime.ToUniversalTime() -lt $before -or
            $env:HC_SESSION -cne $session -or ($launch -and $launch.core -cne $status.core.id)) {
            throw 'Refusing to stop an unrelated core'
        }
        $stop=Read-Core server --json stop
        if (!$stop.stopped -or !$server.WaitForExit(5000)) { throw 'Trial core did not stop' }
    }
}
"#;

pub fn run(
    dir: &Path,
    driver: &Path,
    job: &str,
    owner: &str,
    case: &str,
    direct: bool,
    deadline_ms: u64,
) -> Result<Value, String> {
    let skill = std::path::PathBuf::from(
        std::env::var_os("ORCHESTRATOR_BENCHMARK_BASELINE").ok_or("missing historical baseline")?,
    );
    if !skill.is_absolute()
        || !skill.join("bin/windows-x64/hc.exe").is_file()
        || !skill.join("scripts/desktop-job.ps1").is_file()
    {
        return Err("invalid historical baseline".into());
    }
    let shim = if direct {
        fs::copy(driver, dir.join("codex.exe")).map_err(|e| e.to_string())?;
        "codex.exe"
    } else {
        fs::write(dir.join("codex.ps1"), SHIM).map_err(|e| e.to_string())?;
        "codex.ps1"
    };
    fs::write(dir.join("control.ps1"), CONTROL).map_err(|e| e.to_string())?;
    let out = Command::new("pwsh.exe")
        .current_dir(dir)
        .env("BENCH_SKILL", skill)
        .env("BENCH_DRIVER", driver)
        .env("BENCH_SHIM", shim)
        .env("BENCH_JOB", job)
        .env("BENCH_CASE", case)
        .env("BENCH_END", deadline_ms.to_string())
        .env(
            "HC_SESSION",
            format!("orchestrator-{}", owner.replace('-', "")),
        )
        .env_remove("HC_SOCKET")
        .env_remove("HC_TERMINAL_ID")
        .env("CODEX_THREAD_ID", owner)
        .env("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")
        .env("XDG_CONFIG_HOME", dir.join("config"))
        .env("XDG_STATE_HOME", dir.join("state"))
        .env("XDG_DATA_HOME", dir.join("data"))
        .args(["-NoProfile", "-NonInteractive", "-File", "control.ps1"])
        .output()
        .map_err(|e| e.to_string())?;
    if !out.status.success() {
        return Err(String::from_utf8_lossy(&out.stderr).into_owned());
    }
    serde_json::from_slice(&out.stdout).map_err(|e| e.to_string())
}
