//! Isolated Windows A15 driver. No provider credentials, real queue or model needed.
#[path = "../../support/auth.rs"]
pub mod auth;
mod herdr;
mod meter;
use serde_json::{Value, json};
use std::{
    env, fs,
    io::{self, Write},
    path::Path,
    process::{self, Command, Stdio},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
use windows_sys::Win32::{
    Foundation::{CloseHandle, WAIT_OBJECT_0},
    System::{
        Performance::{QueryPerformanceCounter, QueryPerformanceFrequency},
        Threading::{OpenProcess, PROCESS_SYNCHRONIZE, WaitForSingleObject},
    },
};

fn ticks() -> i64 {
    let mut n = 0;
    assert_ne!(unsafe { QueryPerformanceCounter(&mut n) }, 0);
    n
}
fn hz() -> i64 {
    let mut n = 0;
    assert_ne!(unsafe { QueryPerformanceFrequency(&mut n) }, 0);
    n
}
fn utc() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis() as u64
}
fn ms(n: i64) -> f64 {
    (n as f64 * 1_000_000.0 / hz() as f64).round() / 1000.0
}
fn stamp(file: &str) {
    fs::write(file, ticks().to_string()).unwrap()
}
fn read(name: &str) -> String {
    fs::read_to_string(name).unwrap()
}
fn worker() {
    let case = read("case");
    if matches!(case.as_str(), "cancel" | "silent") {
        let mut child = Command::new(env::current_exe().unwrap())
            .arg("leaf")
            .spawn()
            .unwrap();
        while !Path::new("leaf_pid").exists() {
            thread::sleep(Duration::from_millis(2))
        }
        fs::write("pid", process::id().to_string()).unwrap();
        stamp("started");
        let _ = child.wait();
        return;
    }
    stamp("started");
    println!(r#"{{"type":"step_start","sessionID":"fixture"}}"#);
    if case == "flood" {
        let line = json!({"type":"progress","pad":"x".repeat(8000)}).to_string();
        for _ in 0..1152 {
            println!("{line}")
        }
    }
    let text = fs::read_to_string("replay").unwrap_or_else(|_| {
        if case == "hold" || case == "blocked" {
            "BLOCKED: Missing capacity".into()
        } else {
            "BOXES-12".into()
        }
    });
    let line = json!({"type":"text","part":{"text":text}}).to_string();
    stamp("emitted");
    println!("{line}");
    io::stdout().flush().unwrap();
    if case == "hold" {
        thread::sleep(Duration::from_millis(3500))
    }
    println!(r#"{{"type":"step_finish","part":{{"reason":"stop"}}}}"#);
    io::stdout().flush().unwrap();
    stamp("exiting");
}
fn receiver(args: &[String]) {
    if args.get(1).is_some_and(|x| x == "--help") {
        println!("--resume");
        return;
    }
    let seen = ticks();
    assert_eq!(args.len(), 6);
    assert_eq!(args[2], read("owner"));
    let job = read("job");
    assert!(args[4].contains(&job) && !args[4].contains("BOXES-") && !args[4].contains("BLOCKED:"));
    let kind = args[4]
        .split_once(&job)
        .unwrap()
        .1
        .split_whitespace()
        .next()
        .unwrap()
        .trim_end_matches('.');
    writeln!(
        fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open("received")
            .unwrap(),
        "{seen} {kind}"
    )
    .unwrap();
    stamp("returning");
}

fn observe_exit(dir: &Path) -> Option<i64> {
    let start = Instant::now();
    let mut handles = vec![];
    for name in ["pid", "leaf_pid"] {
        loop {
            if let Some(pid) = fs::read_to_string(dir.join(name))
                .ok()
                .and_then(|s| s.parse::<u32>().ok())
            {
                // Only wait on handles of the trial's synthetic worker pair.
                let h = unsafe { OpenProcess(PROCESS_SYNCHRONIZE, 0, pid) };
                if h.is_null() {
                    return None;
                }
                handles.push(h);
                break;
            }
            if start.elapsed() > Duration::from_secs(9) {
                return None;
            }
            thread::sleep(Duration::from_millis(1))
        }
    }
    let mut ok = true;
    for h in handles {
        unsafe {
            ok &= WaitForSingleObject(h, 15000) == WAIT_OBJECT_0;
            CloseHandle(h);
        }
    }
    ok.then(ticks)
}
fn observe_commit(path: &Path, job: &str) -> Option<i64> {
    let start = Instant::now();
    let db = loop {
        if let Ok(db) =
            rusqlite::Connection::open_with_flags(path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)
        {
            break db;
        }
        if start.elapsed() > Duration::from_secs(5) {
            return None;
        }
        thread::sleep(Duration::from_millis(1));
    };
    db.busy_timeout(Duration::from_millis(5)).ok()?;
    while start.elapsed() < Duration::from_secs(15) {
        if db
            .query_row("SELECT 1 FROM notices WHERE job=?", [job], |_| Ok(()))
            .is_ok()
        {
            return Some(ticks());
        }
        thread::sleep(Duration::from_millis(2));
    }
    None
}

fn rust(
    dir: &Path,
    driver: &Path,
    job: &str,
    owner: &str,
    case: &str,
    deadline: u64,
    hashes: &auth::Hashes,
) -> Result<Value, String> {
    let engine = driver
        .parent()
        .unwrap()
        .parent()
        .unwrap()
        .join("orchestrator.exe");
    let body = json!({"harness":"opencode","job":job,"program":driver,"prompt":"fixture","model":"opencode-go/glm-5.4","effort":"max","notify":true,"deadline_ms":deadline});
    let mut cmd = Command::new(engine);
    cmd.current_dir(dir)
        .env("ORCHESTRATOR_STATE", dir)
        .env("ORCHESTRATOR_CODEX", driver)
        .env("CODEX_THREAD_ID", owner)
        .env("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop");
    auth::authorize_with_hashes(&mut cmd, &body, hashes);
    cmd.env("ORCHESTRATOR_TIMING", "1");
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
    let journal = dir.join("prototype.sqlite3");
    let committed = thread::scope(|scope| {
        let observer = scope.spawn(|| observe_commit(&journal, job));
        if case == "cancel" {
            let wait = Instant::now();
            while !dir.join("started").is_file() && wait.elapsed() < Duration::from_secs(5) {
                thread::sleep(Duration::from_millis(3))
            }
            thread::sleep(Duration::from_millis(20));
            fs::write(dir.join("cancel_ticks"), ticks().to_string()).unwrap();
            let result = Command::new(cmd.get_program())
                .current_dir(dir)
                .env("CODEX_THREAD_ID", owner)
                .env("ORCHESTRATOR_STATE", dir)
                .args(["cancel", job])
                .output()
                .unwrap();
            if !result.status.success() {
                eprintln!("failed cancellation")
            }
        }
        observer.join().unwrap()
    });
    let out = p.wait_with_output().unwrap();
    if !out.status.success() {
        return Err(String::from_utf8_lossy(&out.stderr).into_owned());
    }
    let v: Value = serde_json::from_slice(&out.stdout).map_err(|e| e.to_string())?;
    let first = &v["events"][0];
    let expected_text = fs::read_to_string(dir.join("replay")).unwrap_or_else(|_| {
        if matches!(case, "hold" | "blocked") {
            "BLOCKED: Missing capacity".into()
        } else {
            "BOXES-12".into()
        }
    });
    let valid = v["events"]
        .as_array()
        .is_some_and(|events| events.len() == 1)
        && v["settled"].is_number()
        && v["owner"] == owner
        && v["job"] == job
        && v["state"] == first["kind"]
        && match case {
            "flood" => {
                v["truncated"] == true
                    && v["reason"] == "output truncated"
                    && v["complete"] == false
            }
            "cancel" | "silent" => v["complete"] == false,
            _ => {
                v["complete"] == true
                    && v["report"] == expected_text
                    && v["code"] == 0
                    && v["reason"].is_null()
            }
        };
    Ok(
        json!({"event":first["kind"],"receipt":first["delivery"],"worker_exit":v["code"],"end_state":v["state"],"reason":v["reason"],
        "decision_utc_ms":first["created"],"worker_finished_utc_ms":v["settled"],"commit_ticks":v["timing"]["commit"],
        "timing":v["timing"],"observed_ticks":committed,"report_valid":valid,
        "queue_utc_ms":first["queue_ms"],"retained_bytes":journal.metadata().unwrap().len()}),
    )
}

fn trial(backend: &str, case: &str, round: usize, replay: Option<&str>) -> Value {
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
    for (key, value) in [
        ("case", case),
        ("owner", &owner),
        ("job", &job),
        ("driver", driver.to_str().unwrap()),
    ] {
        fs::write(dir.join(key), value).unwrap()
    }
    if let Some(text) = replay {
        fs::write(dir.join("replay"), text).unwrap()
    }
    let hashes = (backend == "rust").then(|| auth::hashes(&driver, "fixture"));
    let watch = if matches!(case, "cancel" | "silent") {
        let d = dir.to_owned();
        Some(thread::spawn(move || observe_exit(&d)))
    } else {
        None
    };
    let meter = meter::Meter::begin().unwrap();
    let budget = if case == "silent" { 3500 } else { 18000 };
    let start = ticks();
    let base = utc();
    let deadline = base + budget;
    let res = if let Some(hashes) = &hashes {
        rust(dir, &driver, &job, &owner, case, deadline, hashes)
    } else {
        herdr::run(
            dir,
            &driver,
            &job,
            &owner,
            case,
            backend == "herdr-direct",
            deadline,
        )
    };
    let end = ticks();
    let stopped = watch.and_then(|h| h.join().unwrap());
    let mut v = meter.finish().unwrap();
    let pids = v
        .as_object_mut()
        .unwrap()
        .remove("sampled_pids")
        .unwrap_or(Value::Null);
    v.as_object_mut().unwrap().remove("ws_limitations");
    match res {
        Ok(mut info) => {
            if backend != "rust" {
                for key in ["core_pid", "holder_pid"] {
                    let pid = info
                        .as_object_mut()
                        .unwrap()
                        .remove(key)
                        .unwrap_or(Value::Null);
                    v[format!("{key}_seen")] =
                        json!(pids.as_array().is_some_and(|ids| ids.contains(&pid)));
                }
            }
            v.as_object_mut()
                .unwrap()
                .append(info.as_object_mut().unwrap())
        }
        Err(e) => {
            eprintln!("{backend}/{case}: {e}");
            v["error"] = json!("backend error")
        }
    }
    let mark = |name: &str| {
        fs::read_to_string(dir.join(name))
            .ok()
            .and_then(|s| s.trim().parse::<i64>().ok())
    };
    let lines = fs::read_to_string(dir.join("received")).unwrap_or_default();
    let mut notices = lines.lines();
    let first = notices.next().and_then(|s| s.split_once(' '));
    let seen = first.and_then(|(s, _)| s.parse::<i64>().ok());
    let event = first.map(|(_, s)| s);
    let origin = match case {
        "silent" => Some(start + budget as i64 * hz() / 1000),
        "cancel" => mark("cancel_ticks"),
        "done" => mark("exiting"),
        _ => mark("emitted"),
    };
    let commit = v["commit_ticks"].as_i64();
    let elapsed = |point: Option<i64>, from: Option<i64>| point.zip(from).map(|(a, b)| ms(a - b));
    let expected = match case {
        "hold" | "blocked" => "blocked",
        "silent" => "timed-out",
        "flood" => "failed",
        "cancel" if backend == "rust" => "cancelled",
        "cancel" => "failed",
        _ => "finished",
    };
    let ordered = mark("started").is_some_and(|t| t >= start)
        && origin.zip(seen).is_some_and(|(a, b)| a <= b)
        && seen
            .zip(mark("returning"))
            .is_some_and(|(a, b)| a <= b && b <= end)
        && (case != "hold" || seen.zip(mark("exiting")).is_some_and(|(a, b)| a < b))
        && (!matches!(case, "cancel" | "silent") || stopped.is_some());
    let timing = &v["timing"];
    let valid = if backend == "rust" {
        let ordered_ticks = [
            timing["receipt"].as_i64(),
            commit,
            timing["queue_start"].as_i64(),
            seen,
            mark("returning"),
            timing["queue_return"].as_i64(),
        ];
        v["report_valid"] == true
            && ordered_ticks
                .windows(2)
                .all(|pair| pair[0].zip(pair[1]).is_some_and(|(a, b)| a <= b))
            && v["observed_ticks"].is_number()
            && timing["worker_exit"].is_number()
    } else {
        v["core_pid_seen"] == true && v["holder_pid_seen"] == true && v["supervisor_exit"] == 0
    };
    let metadata = json!({"backend":backend,"case":case,"round":round,"start_utc_ms":base,"start_ticks":start,"ticks_per_sec":hz(),"origin_ticks":origin,
        "termination_ms":elapsed(timing["termination_start"].as_i64(),origin),
        "launch_ms":elapsed(mark("started"),Some(start)),"callback_ms":elapsed(seen,origin),"commit_ms":elapsed(commit,origin),"tree_exit_ms":elapsed(stopped,origin),
        "callback_ticks":seen,"return_ticks":mark("returning"),"emitted_ticks":mark("emitted"),"exit_marker_ticks":mark("exiting"),
        "elapsed_ms":ms(end-start),"notices":lines.lines().count(),"expected":expected,
        "ok":valid&&ordered&&event==Some(expected)&&v["event"]==expected&&v["receipt"]=="accepted"&&notices.next().is_none()&&v["active_end"]==0});
    v.as_object_mut()
        .unwrap()
        .extend(metadata.as_object().unwrap().clone());
    v
}
fn main() {
    let a: Vec<_> = env::args().skip(1).collect();
    match a.first().map(String::as_str) {
        Some("run") => worker(),
        Some("leaf") => {
            fs::write("leaf_pid", process::id().to_string()).unwrap();
            thread::sleep(Duration::from_secs(12))
        }
        Some("queue") => receiver(&a),
        Some("trial") => println!(
            "{}",
            trial(
                &a[1],
                &a[2],
                a[3].parse().unwrap(),
                a.get(4).map(String::as_str)
            )
        ),
        Some("suite") => {
            let first: usize = a[1].parse().unwrap();
            let last: usize = a[2].parse().unwrap();
            let mut file = fs::OpenOptions::new()
                .create_new(true)
                .write(true)
                .open(&a[3])
                .unwrap();
            let backends: &[&str] = if env::var_os("ORCHESTRATOR_BENCHMARK_BASELINE").is_some() {
                &["rust", "herdr", "herdr-direct"]
            } else {
                &["rust"]
            };
            for round in first..=last {
                for (i, case) in ["done", "hold", "silent", "cancel", "flood"]
                    .iter()
                    .enumerate()
                {
                    for k in 0..backends.len() {
                        let b = backends[(i + k + round) % backends.len()];
                        let out = Command::new(env::current_exe().unwrap())
                            .args(["trial", b, case, &round.to_string()])
                            .output()
                            .unwrap();
                        let value=serde_json::from_slice::<Value>(&out.stdout).unwrap_or_else(|_|json!({"round":round,"case":case,"backend":b,"ok":false,"error":"driver failed"}));
                        if value["ok"] != true && *case != "flood" {
                            eprintln!(
                                "failed {round}/{b}/{case}: {}",
                                String::from_utf8_lossy(&out.stderr)
                            )
                        }
                        writeln!(file, "{value}").unwrap();
                        file.flush().unwrap()
                    }
                }
                println!("round {round} complete");
            }
        }
        _ => panic!(
            "acceptance suite FIRST_ROUND LAST_ROUND NEW_FILE | trial BACKEND CASE ROUND [SYNTHETIC_REPLY]"
        ),
    }
}
