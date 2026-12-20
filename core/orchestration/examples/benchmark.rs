//! Paired, serial benchmark. The queue is always a local recorder.
#[path = "../support/auth.rs"]
pub mod auth;
use serde_json::{Value, json};
use std::{
    env, fs,
    io::Write,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    thread,
    time::{Duration, SystemTime, UNIX_EPOCH},
};

fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis() as u64
}
fn file(name: &str) -> String {
    fs::read_to_string(name).unwrap()
}
fn stamp(name: &str) {
    fs::write(name, now().to_string()).unwrap()
}

// A shared measurement boundary for both transports. Validate the provider's
// exact answer and forward compact events that fit in one terminal line.
fn worker(args: &[String]) {
    let case = file("case");
    stamp("started");
    std::panic::set_hook(Box::new(|info| {
        let _ = fs::write("fixture-error", info.to_string());
    }));
    let result = if Path::new("client").exists() {
        let raw = Command::new(file("client"))
            .args(args)
            .env_remove("XDG_STATE_HOME")
            .env_remove("XDG_CONFIG_HOME")
            .env_remove("XDG_DATA_HOME")
            .env("OPENCODE_CONFIG_CONTENT", r#"{"permission":{"*":"deny"}}"#)
            .stdin(Stdio::null())
            .output()
            .unwrap();
        assert!(raw.status.success(), "provider failed");
        let events = String::from_utf8(raw.stdout)
            .unwrap()
            .lines()
            .map(|line| serde_json::from_str::<Value>(line).unwrap())
            .collect::<Vec<_>>();
        assert!(
            events
                .iter()
                .all(|v| v["type"] != "error" && v["type"] != "tool_use")
        );
        let finish = events.last().unwrap();
        assert_eq!(finish["part"]["reason"], "stop");
        assert!(finish["sessionID"].is_string());
        let answer = events
            .iter()
            .filter(|e| e["type"] == "text")
            .map(|e| e["part"]["text"].as_str().unwrap())
            .collect::<String>();
        let answer = answer.trim().lines().next().expect("missing answer");
        if case == "done" {
            assert_eq!(answer, "BOXES-12")
        } else {
            assert!(answer.starts_with("BLOCKED:") && answer.len() < 160)
        }
        fs::write("captured", answer).unwrap();
        answer.to_owned()
    } else if case == "done" {
        "BOXES-12".into()
    } else {
        "BLOCKED: Missing capacity".into()
    };
    println!("{}", json!({"type":"step_start","sessionID":"bench"}));
    stamp("emitted");
    println!("{}", json!({"type":"text","part":{"text":result}}));
    std::io::stdout().flush().unwrap();
    if case == "hold" {
        thread::sleep(Duration::from_millis(3500))
    }
    println!("{}", json!({"type":"step_finish","part":{"reason":"stop"}}));
    stamp("exiting");
}
fn queue(args: &[String]) {
    if args.get(1).is_some_and(|s| s == "--help") {
        println!("--resume");
        return;
    }
    assert_eq!(args[2], file("owner"));
    assert!(args[4].contains(&file("job")));
    assert!(!args[4].contains("BOXES-") && !args[4].contains("BLOCKED:"));
    let event = if args[4].contains(" finished.") {
        "finished"
    } else if args[4].contains(" blocked.") {
        "blocked"
    } else {
        "other"
    };
    writeln!(
        fs::OpenOptions::new()
            .append(true)
            .create(true)
            .open("received")
            .unwrap(),
        "{} {event}",
        now()
    )
    .unwrap()
}

const HERDR: &str = r#"
$ErrorActionPreference='Stop'
if ((Get-Command codex).Source -ne (Join-Path $PWD.Path $env:BENCH_SHIM)) {throw 'Unisolated CLI'}
$job=Get-Content -Raw ./job
$runner=Join-Path $env:BENCH_SKILL 'scripts/desktop-job.ps1'
$hc=Join-Path $env:BENCH_SKILL 'bin/windows-x64/hc.exe'
$workerArgs=@('run','--standalone','--agent','build','--format','json','--model','opencode-go/glm-5.4#max',$env:BENCH_TASK)
$receipt=& $runner -Job $job -Program $env:BENCH_DRIVER -WorkerArgs $workerArgs -Deadline ([DateTimeOffset]::FromUnixTimeMilliseconds([long]$env:BENCH_END))
$null=& $hc wait --json --timeout 155 $receipt.supervisor
$report=& $runner -Job $job -Receive
if($report.state -ne 'finished' -or $report.supervisorExit -ne 0 -or $report.exitCode -ne 0 -or $report.receipt -notmatch 'UTC_MS=(\d+)'){
  throw ($report | ConvertTo-Json -Depth 5)
}
$matches[1] | Set-Content decision
& $runner -Job $job -Receive -Remove
"#;
const SHIM: &str = r#"
if ($args[1] -eq '--help') { '--resume'; exit 0 }
& (Get-Content -LiteralPath "$PSScriptRoot/driver" -Raw) @args
exit $LASTEXITCODE
"#;

fn checked(out: std::process::Output) -> String {
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    String::from_utf8(out.stdout).unwrap()
}

fn trial(client: Option<&Path>, index: usize, backend: &str, engine: &Path) {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    let driver = env::current_exe().unwrap();
    let job = format!(
        "{:032x}",
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    );
    let owner = format!(
        "{}-{}-{}-{}-{}",
        &job[..8],
        &job[8..12],
        &job[12..16],
        &job[16..20],
        &job[20..]
    );
    let case = ["done", "blocked", "hold"][index % 3];
    let task = if case == "done" {
        "Each box holds 13. Return BOXES- followed by the minimum box count."
    } else {
        "The box capacity is intentionally missing. Do not assume it. Return one short line starting BLOCKED: asking for the missing input."
    };
    let prompt = format!(
        "Synthetic arithmetic. No tools. Pack {} items into whole boxes. {task}",
        144 + index % 6
    );
    for (key, value) in [
        ("case", case),
        ("owner", &owner),
        ("job", &job),
        ("driver", driver.to_str().unwrap()),
    ] {
        fs::write(dir.join(key), value).unwrap()
    }
    if let Some(path) = client {
        fs::write(dir.join("client"), path.to_str().unwrap()).unwrap()
    }
    let session = format!("orchestrator-{job}");
    let setup = |cmd: &mut Command| {
        cmd.current_dir(dir)
            .env("HC_SESSION", &session)
            .env_remove("HC_SOCKET")
            .env_remove("HC_TERMINAL_ID")
            .env("CODEX_THREAD_ID", &owner)
            .env("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")
            .env("XDG_CONFIG_HOME", dir.join("config"))
            .env("XDG_STATE_HOME", dir.join("state"))
            .env("XDG_DATA_HOME", dir.join("data"));
    };
    let shim = if backend == "herdr-direct" {
        fs::copy(&driver, dir.join("codex.exe")).unwrap();
        "codex.exe"
    } else {
        fs::write(dir.join("codex.ps1"), SHIM).unwrap();
        "codex.ps1"
    };
    let hashes = (backend == "rust").then(|| auth::hashes(&driver, &prompt));
    let start = now();
    let deadline = start + 140000;
    let decision = if backend != "rust" {
        let skill = baseline().expect("select an archived benchmark baseline");
        let hc = skill.join("bin/windows-x64/hc.exe");
        fs::write(dir.join("control.ps1"), HERDR).unwrap();
        let mut cmd = Command::new("pwsh.exe");
        setup(&mut cmd);
        let out = cmd
            .env("BENCH_SKILL", &skill)
            .env("BENCH_DRIVER", &driver)
            .env("BENCH_SHIM", shim)
            .env("BENCH_TASK", &prompt)
            .env("BENCH_END", deadline.to_string())
            .env(
                "PATH",
                format!("{};{}", dir.display(), env::var("PATH").unwrap()),
            )
            .args(["-NoProfile", "-NonInteractive", "-File", "control.ps1"])
            .output()
            .unwrap();
        let mut status = Command::new(&hc);
        setup(&mut status);
        let server = status
            .args(["server", "--json", "status"])
            .output()
            .unwrap();
        if server.status.success() {
            let meta: Value = serde_json::from_slice(&server.stdout).unwrap();
            assert_eq!(meta["live"], 0);
            let mut stop = Command::new(&hc);
            setup(&mut stop);
            checked(stop.args(["server", "--json", "stop"]).output().unwrap());
        }
        checked(out);
        fs::read_to_string(dir.join("decision"))
            .unwrap()
            .trim()
            .parse::<u64>()
            .unwrap()
    } else {
        let body = json!({"harness":"opencode","job":job,"program":driver,"prompt":prompt,"model":"opencode-go/glm-5.4","effort":"max","notify":true,"deadline_ms":deadline});
        let mut cmd = Command::new(engine);
        setup(&mut cmd);
        cmd.env("ORCHESTRATOR_STATE", dir)
            .env("ORCHESTRATOR_CODEX", &driver);
        auth::authorize_with_hashes(&mut cmd, &body, hashes.as_ref().unwrap());
        let mut p = cmd
            .arg("run")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        p.stdin
            .take()
            .unwrap()
            .write_all(body.to_string().as_bytes())
            .unwrap();
        let v: Value = serde_json::from_str(&checked(p.wait_with_output().unwrap())).unwrap();
        assert_eq!(v["events"][0]["delivery"], "accepted", "{v}");
        v["events"][0]["created"].as_u64().unwrap()
    };
    if let Ok(reason) = fs::read_to_string(dir.join("fixture-error")) {
        panic!("{reason}")
    }
    let read = |name: &str| fs::read_to_string(dir.join(name)).unwrap();
    let timestamp = |name: &str| read(name).parse::<u64>().unwrap();
    let received = read("received");
    assert_eq!(received.lines().count(), 1);
    let (at, event) = received.trim().split_once(' ').unwrap();
    assert_eq!(
        event,
        if case == "done" {
            "finished"
        } else {
            "blocked"
        }
    );
    let emitted = timestamp("emitted");
    println!(
        "{}",
        json!({"trial":index+1,"backend":backend,"case":case,
        "live":client.is_some(),"reply":client.map(|_|read("captured")),
        "launch_ms":timestamp("started")-start,"work_ms":emitted-timestamp("started"),
        "decision_ms":decision.saturating_sub(emitted),"receipt_ms":at.parse::<u64>().unwrap()-emitted,
        "before_exit":decision<timestamp("exiting")})
    );
}
fn baseline() -> Option<PathBuf> {
    let path = PathBuf::from(env::var_os("ORCHESTRATOR_BENCHMARK_BASELINE")?);
    assert!(
        path.is_absolute()
            && path.join("bin/windows-x64/hc.exe").is_file()
            && path.join("scripts/desktop-job.ps1").is_file(),
        "invalid archived baseline"
    );
    Some(path)
}
fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("run") => return worker(&args),
        Some("queue") => return queue(&args),
        Some("--live" | "--live-one" | "--fixture") => {}
        _ => panic!(
            "benchmark --fixture or --live ABSOLUTE_OPENCODE_EXE or --live-one ABSOLUTE_OPENCODE_EXE 1..6"
        ),
    }
    let client = (args[0] != "--fixture").then(|| PathBuf::from(&args[1]));
    if let Some(path) = &client {
        assert!(path.is_absolute() && path.is_file())
    }
    let engine = env::current_exe()
        .unwrap()
        .parent()
        .unwrap()
        .parent()
        .unwrap()
        .join("orchestrator.exe");
    assert!(engine.is_file(), "Build the release binary first");
    let compare = baseline().is_some();
    if let Some(client) = client {
        let trials = if args[0] == "--live-one" {
            let n = args[2].parse::<usize>().unwrap();
            assert!((1..=6).contains(&n));
            n - 1..n
        } else {
            0..6
        };
        for i in trials {
            trial(
                Some(&client),
                i,
                if !compare || i % 2 == 0 {
                    "rust"
                } else {
                    "herdr"
                },
                &engine,
            )
        }
    } else {
        let rounds = args.get(1).map_or(1, |s| s.parse::<usize>().unwrap());
        let backends: &[&str] = if compare {
            &["rust", "herdr", "herdr-direct"]
        } else {
            &["rust"]
        };
        for i in 0..rounds * 3 {
            for k in 0..backends.len() {
                trial(None, i, backends[(k + i + i / 3) % backends.len()], &engine)
            }
        }
    }
}
