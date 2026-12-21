//! The test executable doubles as a model, descendant process and private queue.
#[path = "../support/auth.rs"]
mod auth;

use serde_json::{Value, json};
use std::{
    env, fs,
    io::{Read, Write},
    path::Path,
    process::{Command, Output, Stdio},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
const OWNER: &str = "11111111-2222-4333-8444-555555555555";
const JOB: &str = "11111111111111111111111111111111";
const SECRET: &str = "private text";
fn now() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis()
}
fn wait_for(mut check: impl FnMut() -> bool) {
    let t = Instant::now();
    while !check() {
        assert!(t.elapsed() < Duration::from_secs(6));
        thread::sleep(Duration::from_millis(30))
    }
}

fn fixture(args: &[String]) {
    match args[0].as_str() {
        "--print" => {
            let mut prompt = String::new();
            std::io::stdin().read_to_string(&mut prompt).unwrap();
            assert_eq!(prompt, SECRET);
            assert!(env::var_os("CODEX_APP_TOOLS_PIPE_PATH").is_none());
            if args.contains(&"--mode=ask".to_owned()) {
                assert!(args.contains(&"--disable-auto-update".to_owned()));
                assert!(args.contains(&"json".to_owned()));
            } else {
                assert!(args.windows(2).any(|p| p == ["--tools", ""]));
                assert_eq!(env::var("CLAUDE_CODE_EFFORT_LEVEL").unwrap(), "high");
                println!(
                    "{}",
                    json!({"type":"system","subtype":"init","session_id":"s","model":"claude-sonnet-4-6","tools":[]})
                );
                println!(
                    "{}",
                    json!({"type":"assistant","session_id":"s","message":{"model":"claude-sonnet-4-6","content":[{"type":"text","text":prompt}]}})
                );
            }
            println!(
                "{}",
                json!({"type":"result","session_id":"s","subtype":"success","is_error":false,"result":prompt,"stop_reason":"end_turn","permission_denials":[]})
            );
            return;
        }
        "queue" => {
            assert!(env::var_os("HC_TERMINAL_SOCKET").is_none());
            assert_eq!(args[1], "--thread");
            assert_eq!(args[2], OWNER);
            assert_eq!(args[3], "--message");
            assert_eq!(args[5], "--resume");
            assert!(!args[4].contains(SECRET));
            eprintln!("message was queued, but could not resume thread: {SECRET}");
            writeln!(
                fs::OpenOptions::new()
                    .append(true)
                    .create(true)
                    .open("calls")
                    .unwrap(),
                "{}",
                args[4]
            )
            .unwrap();
            return;
        }
        "descendant" => {
            thread::sleep(Duration::from_millis(1700));
            fs::write("escaped", "!").unwrap();
            return;
        }
        "--no-daemon" => {
            let mut input = String::new();
            std::io::stdin().read_to_string(&mut input).unwrap();
            assert_eq!(input, "stdin sample");
            println!(
                "{}",
                json!({"type":"thread.started","thread_id":"test-thread"})
            );
            println!(
                "{}",
                json!({"type":"item.completed","item":{"type":"agent_message","text":"final"}})
            );
            println!("{}", json!({"type":"turn.completed"}));
            return;
        }
        "run" => {}
        _ => panic!("bad invocation"),
    }
    assert!(env::var_os("CODEX_THREAD_ID").is_none());
    for key in [
        "ORCHESTRATOR_AUTH",
        "NODE_OPTIONS",
        "ANTHROPIC_API_KEY",
        "UNRELATED_CANARY",
        "HC_TERMINAL_SOCKET",
    ] {
        assert!(
            env::var_os(key).is_none(),
            "{key} should not reach OpenCode"
        );
    }
    assert!(args.contains(&"opencode-go/glm-5.4#max".to_string()));
    let prompt = args.last().unwrap();
    if prompt == "flood" {
        println!("{}", "x".repeat(1_100_000));
        return;
    }
    println!("{}", json!({"type":"step_start","sessionID":"fixture"}));
    if prompt == "invalid" {
        println!("not JSON");
        return;
    }
    if prompt == "error" {
        println!("{}", json!({"type":"error"}))
    }
    if prompt == "block" {
        println!("{}", json!({"type":"text","part":{"text":"BLOC"}}));
        println!(
            "{}",
            json!({"type":"text","part":{"text":"KED: private text"}})
        );
        thread::sleep(Duration::from_millis(450));
    } else {
        println!("{}", json!({"type":"text","part":{"text":prompt}}))
    }
    if prompt == "hang" {
        let mut child = Command::new(env::current_exe().unwrap())
            .arg("descendant")
            .spawn()
            .unwrap();
        fs::write("started", "yes").unwrap();
        let _ = child.wait();
    }
    println!("{}", json!({"type":"step_finish","part":{"reason":"stop"}}))
}

fn request(path: &Path, job: &str, prompt: &str) -> Value {
    json!({"job":job,"harness":"opencode","program":path,"model":"opencode-go/glm-5.4","effort":"max","prompt":prompt,"deadline_ms":now()+10000,"notify":true})
}
fn invoke(
    folder: &Path,
    args: &[&str],
    data: Option<Value>,
    owner: &str,
    context: &[(&str, &str)],
) -> Output {
    let mut cmd = Command::new(folder.join("orchestrator.exe"));
    cmd.args(args)
        .current_dir(folder)
        .env("PATH", folder)
        .env("CODEX_THREAD_ID", owner)
        .env("CODEX_APP_TOOLS_PIPE_PATH", "synthetic")
        .env("NODE_OPTIONS", "synthetic")
        .env("ANTHROPIC_API_KEY", "synthetic")
        .env("UNRELATED_CANARY", "synthetic")
        .env_remove("CODEX_INTERNAL_ORIGINATOR_OVERRIDE")
        .env_remove("HC_TERMINAL_ID")
        .env_remove("HC_TERMINAL_SOCKET")
        .env_remove("HC_SCOPE")
        .envs(context.iter().copied())
        .env("ORCHESTRATOR_STATE", folder)
        .env("ORCHESTRATOR_CODEX", env::current_exe().unwrap())
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if let Some(body) = &data {
        auth::authorize(&mut cmd, body);
    }
    let mut p = cmd.spawn().unwrap();
    if let Some(body) = data {
        p.stdin
            .take()
            .unwrap()
            .write_all(body.to_string().as_bytes())
            .unwrap()
    }
    p.wait_with_output().unwrap()
}
fn checked(out: Output) -> Value {
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(&out.stdout).unwrap()
}
fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    if matches!(
        args.first().map(String::as_str),
        Some("run" | "queue" | "--no-daemon" | "descendant" | "--print")
    ) {
        return fixture(&args);
    }
    let dir = tempfile::Builder::new()
        .prefix("portable 測試 ")
        .tempdir()
        .unwrap();
    let folder = dir.path();
    fs::copy(
        env!("CARGO_BIN_EXE_orchestrator"),
        folder.join("orchestrator.exe"),
    )
    .unwrap();
    let exe = env::current_exe().unwrap();
    let make = |num: u8, prompt: &str| request(&exe, &format!("{num:032x}"), prompt);
    let desktop = [("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")];
    let call = |args: &[&str], data: Option<Value>| invoke(folder, args, data, OWNER, &desktop);
    let run = |r: Value| checked(call(&["run"], Some(r)));
    let mut preview = make(9, "no launch");
    preview["harness"] = json!("cursor");
    assert!(!call(&["run"], Some(preview)).status.success());
    let mut expired = make(10, "expired");
    expired["deadline_ms"] = json!(now() - 1);
    assert!(!call(&["run"], Some(expired)).status.success());
    let missing = request(&folder.join("missing.exe"), JOB, "no launch");
    let out = call(&["run"], Some(missing));
    assert!(!out.status.success());
    assert!(
        String::from_utf8_lossy(&out.stderr).starts_with("missing_worker:"),
        "{out:?}"
    );
    assert_eq!(checked(call(&["pending"], None)), json!([]));
    let arg = "path with spaces \"; & %! Ω \\";
    let r = run(make(1, arg));
    assert_eq!(r["report"], arg);
    assert_eq!(r["state"], "finished");
    assert_eq!(r["events"][0]["delivery"], "accepted");
    assert_eq!(r["events"][0]["warning"], "resume_failed");
    assert!(r["events"][0]["queue_ms"].is_i64());
    assert!(!r.to_string().contains(SECRET));
    assert!(!call(&["run"], Some(make(1, "different"))).status.success());
    assert!(
        !invoke(
            folder,
            &["receive", r["job"].as_str().unwrap()],
            None,
            "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            &desktop
        )
        .status
        .success()
    );
    let block = run(make(2, "block"));
    assert_eq!(block["state"], "blocked");
    assert_eq!(block["events"].as_array().unwrap().len(), 1);
    assert!(block["events"][0]["created"].as_i64().unwrap() < block["settled"].as_i64().unwrap());
    assert_eq!(
        fs::read_to_string(folder.join("calls"))
            .unwrap()
            .lines()
            .count(),
        2
    );
    let blocked = block["job"].as_str().unwrap();
    assert_eq!(checked(call(&["receive", blocked], None)), block);
    for i in 0..2 {
        assert!(
            call(&["ack", blocked, "blocked"], None).status.success(),
            "{i}"
        )
    }
    assert!(call(&["remove", blocked], None).status.success());
    assert!(!call(&["receive", blocked], None).status.success());
    assert_eq!(
        checked(call(&["receive", r["job"].as_str().unwrap()], None)),
        r
    );
    let herdr = [
        ("HC_TERMINAL_ID", "t17"),
        ("HC_TERMINAL_SOCKET", r"\\.\pipe\herdr-test"),
        ("HC_SCOPE", "test-scope"),
    ];
    let denied = invoke(
        folder,
        &["run"],
        Some(make(13, "partial context")),
        OWNER,
        &herdr[..2],
    );
    assert!(!denied.status.success());
    assert!(
        String::from_utf8_lossy(&denied.stderr)
            .contains("expected Codex Desktop or a local Herdr terminal")
    );
    let report = checked(invoke(
        folder,
        &["run"],
        Some(make(13, "herdr report")),
        OWNER,
        &herdr,
    ));
    assert_eq!(report["owner"], OWNER);
    assert_eq!(report["report"], "herdr report");
    assert_eq!(report["state"], "finished");
    assert_eq!(report["events"][0]["delivery"], "accepted");
    let mut c = make(3, "stdin sample");
    c["harness"] = json!("codex");
    c["model"] = json!("demo");
    c["effort"] = json!("high");
    assert_eq!(run(c)["state"], "finished");
    let mut claude = make(11, SECRET);
    claude["harness"] = json!("claude");
    claude["model"] = json!("claude-sonnet-4-6");
    claude["effort"] = json!("high");
    assert_eq!(run(claude)["state"], "finished");
    let agent = folder.join("cursor-agent.exe");
    fs::copy(&exe, &agent).unwrap();
    let mut cursor = make(12, SECRET);
    cursor["program"] = json!(agent);
    cursor["harness"] = json!("cursor");
    cursor["model"] = json!("sonnet-4-thinking");
    cursor["effort"] = json!("default");
    assert_eq!(run(cursor)["state"], "finished");
    for (n, case) in [(4, "invalid"), (5, "error"), (6, "flood")] {
        assert_eq!(run(make(n, case))["state"], "failed")
    }
    let mut late = make(7, "hang");
    late["deadline_ms"] = json!(now() + 650);
    assert_eq!(run(late)["state"], "timed-out");
    assert!(folder.join("started").exists());
    fs::remove_file(folder.join("started")).unwrap();
    checked(call(&["submit"], Some(request(&exe, JOB, "hang"))));
    wait_for(|| folder.join("started").exists());
    let cancel = call(&["cancel", JOB], None);
    assert!(
        cancel.status.success(),
        "{:?}, {:?}",
        cancel,
        checked(call(&["receive", JOB], None))
    );
    wait_for(|| checked(call(&["receive", JOB], None))["state"] == "cancelled");
    thread::sleep(Duration::from_millis(1900));
    assert!(!folder.join("escaped").exists());
    println!(
        "PASS relocated binary, JSON, argv, stdin, Desktop and Herdr callbacks, callback isolation, dedup, ack, bad evidence, timeout, submit/cancel and tree cleanup"
    );
}
