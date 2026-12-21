//! A02–A04, A08 and A12 with a real held worker and a private journal per probe.
#[path = "../support/auth.rs"]
mod auth;
use serde_json::{Value, json};
use std::{
    env, fs,
    io::{Read, Write},
    path::Path,
    process::{Command, Output, Stdio},
    sync::Barrier,
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const OWNER: &str = "11111111-2222-4333-8444-555555555555";
const OTHER: &str = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee";
const LITERAL: &str = "λ \"a b\" & echo expanded > injected & %PATH% $(whoami) \\";

fn wait_for(mut check: impl FnMut() -> bool) {
    let start = Instant::now();
    while !check() {
        assert!(start.elapsed() < Duration::from_secs(12), "fixture timeout");
        thread::sleep(Duration::from_millis(15));
    }
}

fn worker(args: &[String]) {
    // Count actual entries into worker code, independently of launch replies.
    tempfile::Builder::new()
        .prefix("start-")
        .tempfile_in(".")
        .unwrap()
        .keep()
        .unwrap();
    assert!(env::var_os("CODEX_THREAD_ID").is_none());
    assert!(env::var_os("ORCHESTRATOR_AUTH").is_none());
    if args[0] == "--print" {
        assert!(args.windows(2).any(|pair| pair == ["--tools", ""]));
        let mut prompt = String::new();
        std::io::stdin().read_to_string(&mut prompt).unwrap();
        assert_eq!(prompt, LITERAL);
        println!(
            "{}",
            json!({"type":"system","subtype":"init","model":"claude-sonnet-4-6","tools":[],"session_id":"mock"})
        );
        println!(
            "{}",
            json!({"type":"result","subtype":"success","is_error":false,"session_id":"mock","stop_reason":"end_turn","permission_denials":[],"result":prompt})
        );
        return;
    }
    let prompt = args.last().unwrap();
    let config: Value =
        serde_json::from_str(&env::var("OPENCODE_CONFIG_CONTENT").unwrap()).unwrap();
    assert_eq!(config["permission"]["*"], "deny");
    if let Some(label) = prompt.strip_prefix("hold-") {
        assert!(label.bytes().all(|b| b.is_ascii_alphanumeric()));
        // Both mock writers keep the same scratch target open until released.
        let _writer = label.starts_with("writer").then(|| {
            let mut file = fs::OpenOptions::new()
                .create(true)
                .append(true)
                .open("shared")
                .unwrap();
            writeln!(file, "{label}").unwrap();
            file
        });
        fs::write(label, "").unwrap();
        wait_for(|| Path::new("release").exists());
    }
    println!("{}", json!({"type":"step_start","sessionID":"mock"}));
    if prompt == "retry" && args.iter().any(|arg| arg == "fixture/model#max") {
        println!(
            "{}",
            json!({"type":"error","error":{"name":"APIError",
            "data":{"statusCode":503, "isRetryable":true}}})
        );
        std::process::exit(1);
    }
    if prompt == "generic" {
        println!("{}", json!({"type":"error","error":{"name":"APIError"}}));
        std::process::exit(1);
    }
    let text = json!({"argv":args,"cwd":env::current_dir().unwrap()}).to_string();
    println!("{}", json!({"type":"text","part":{"text":text}}));
    println!("{}", json!({"type":"step_finish","part":{"reason":"stop"}}));
}

fn starts(dir: &Path) -> usize {
    fs::read_dir(dir)
        .unwrap()
        .filter(|e| {
            e.as_ref()
                .unwrap()
                .file_name()
                .to_string_lossy()
                .starts_with("start-")
        })
        .count()
}

fn request(n: u8, prompt: &str) -> Value {
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis();
    json!({"job":format!("{n:032x}"), "program":env::current_exe().unwrap(),
        "harness":"opencode","prompt":prompt,"model":"fixture/model","effort":"max",
        "deadline_ms":now+20000})
}

fn background(mut r: Value) -> Value {
    r["notify"] = json!(true);
    r
}

fn invoke(dir: &Path, owner: &str, args: &[&str], body: Option<&Value>) -> Output {
    execute(dir, owner, args, body, |_| {})
}

fn execute(
    dir: &Path,
    owner: &str,
    args: &[&str],
    body: Option<&Value>,
    adjust: impl FnOnce(&mut Command),
) -> Output {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_orchestrator"));
    cmd.current_dir(dir)
        .env_clear()
        .env("SystemRoot", env::var_os("SystemRoot").unwrap())
        .env("TEMP", dir)
        .env("PATH", dir)
        .env("ORCHESTRATOR_STATE", dir)
        .env("ORCHESTRATOR_CODEX", env::current_exe().unwrap())
        .env("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")
        .env("CODEX_THREAD_ID", owner)
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if let Some(body) = body {
        auth::authorize(&mut cmd, body);
    }
    adjust(&mut cmd);
    let mut child = cmd.spawn().unwrap();
    if let Some(body) = body {
        // A malformed thread can cause the process to exit before reading.
        if let Err(e) = child
            .stdin
            .take()
            .unwrap()
            .write_all(body.to_string().as_bytes())
        {
            assert_eq!(e.kind(), std::io::ErrorKind::BrokenPipe);
        }
    }
    child.wait_with_output().unwrap()
}

fn checked(out: Output) -> Value {
    assert!(out.status.success(), "{out:?}");
    serde_json::from_slice(&out.stdout).unwrap()
}

fn rejected(out: Output, category: &str) {
    assert!(
        !out.status.success() && String::from_utf8_lossy(&out.stderr).starts_with(category),
        "{out:?}"
    );
}

fn admission(dir: &Path) {
    for (n, (key, value, category)) in [
        ("effort", json!("unsupported"), "invalid_request:"),
        ("program", json!(dir.join("missing.exe")), "missing_worker:"),
        ("deadline_ms", json!(1), "invalid_deadline:"),
        (
            "workspace",
            json!(dir.join("missing")),
            "workspace_mismatch:",
        ),
        ("protocol", json!(999), "invalid_protocol:"),
        ("permissions", Value::Null, "invalid_authorization:"),
        ("billing", json!("unverified"), "billing_unverified:"),
        ("thread", json!(OTHER), "thread_mismatch:"),
    ]
    .into_iter()
    .enumerate()
    {
        let mut r = request(n as u8 + 1, "invalid");
        let override_policy = !matches!(key, "effort" | "program" | "deadline_ms");
        if !override_policy {
            r[key] = value.clone();
        }
        let out = execute(dir, OWNER, &["run"], Some(&r), |cmd| {
            if override_policy {
                let raw = cmd
                    .get_envs()
                    .find(|(name, _)| *name == "ORCHESTRATOR_AUTH")
                    .unwrap()
                    .1
                    .unwrap()
                    .to_str()
                    .unwrap();
                let mut policy: Value = serde_json::from_str(raw).unwrap();
                policy[key] = value;
                cmd.env("ORCHESTRATOR_AUTH", policy.to_string());
            }
        });
        rejected(out, category);
    }
    let valid = request(10, LITERAL);
    let mut changed = valid.clone();
    changed["prompt"] = json!("unapproved");
    rejected(
        execute(dir, OWNER, &["run"], Some(&changed), |cmd| {
            auth::authorize(cmd, &valid)
        }),
        "request_mismatch:",
    );
    assert!(
        !invoke(dir, "invalid", &["run"], Some(&valid))
            .status
            .success()
    );
    assert_eq!(starts(dir), 0);
    let run = |r: &Value| {
        let result = checked(invoke(dir, OWNER, &["run"], Some(r)));
        assert_eq!(result["state"], "finished", "{result}");
        result
    };
    let report = run(&valid);
    let echo: Value = serde_json::from_str(report["report"].as_str().unwrap()).unwrap();
    assert_eq!(
        echo,
        json!({"argv":["run","--standalone","--agent","build",
        "--format","json","--model","fixture/model#max",LITERAL],"cwd":dir})
    );
    let mut claude = request(11, LITERAL);
    claude["harness"] = json!("claude");
    claude["model"] = json!("claude-sonnet-4-6");
    assert_eq!(run(&claude)["report"], LITERAL);
    assert!(!dir.join("injected").exists());
    assert_eq!(starts(dir), 2);
    println!(
        "A02 10 invalid inputs, 0 starts; exact OpenCode argv/cwd, Claude empty tools argument and literal stdin preserved"
    );

    // Distinguish an absent host approval from a stale executable digest.
    let altered = dir.join("different.exe");
    fs::copy(env::current_exe().unwrap(), &altered).unwrap();
    fs::OpenOptions::new()
        .append(true)
        .open(&altered)
        .unwrap()
        .write_all(b"changed")
        .unwrap();
    let mut unverified = request(12, "unverified");
    unverified["program"] = json!(altered);
    unverified["model"] = json!("opencode-go/glm-5.4");
    let absent = execute(dir, OTHER, &["run"], Some(&unverified), |cmd| {
        cmd.env_remove("ORCHESTRATOR_AUTH");
    });
    rejected(absent, "authorization_required:");
    let stale = execute(dir, OTHER, &["run"], Some(&unverified), |cmd| {
        auth::authorize_with_hashes(
            cmd,
            &unverified,
            &auth::hashes(
                &env::current_exe().unwrap(),
                unverified["prompt"].as_str().unwrap(),
            ),
        );
    });
    rejected(stale, "image_changed:");
    assert_eq!(starts(dir), 2);
    println!("A02 missing authorization and changed executable rejected before launch");
}

fn settled(dir: &Path, id: &str) -> Value {
    let mut report = Value::Null;
    wait_for(|| {
        report = checked(invoke(dir, OWNER, &["receive", id], None));
        report["settled"].is_number()
            && report["events"]
                .as_array()
                .is_some_and(|events| events.iter().all(|e| e["delivery"] == "accepted"))
    });
    report
}

fn duplicates(dir: &Path) {
    let r = background(request(20, "hold-race"));
    let id = r["job"].as_str().unwrap();
    let submit = |r: &Value| invoke(dir, OWNER, &["submit"], Some(r));
    let before = starts(dir);
    let barrier = Barrier::new(16);
    let replies = thread::scope(|scope| {
        let callers: Vec<_> = (0..16)
            .map(|_| {
                scope.spawn(|| {
                    barrier.wait();
                    let receipt = checked(submit(&r));
                    assert_eq!(receipt["job"], id);
                    assert_eq!(receipt["thread"], OWNER);
                    assert_eq!(receipt["deadline"], r["deadline_ms"]);
                    // Discard all receipts. The caller must recover by attempt ID.
                })
            })
            .collect();
        let replies = callers.len();
        for caller in callers {
            caller.join().unwrap();
        }
        replies
    });
    wait_for(|| dir.join("race").exists());
    assert_eq!(replies, 16);
    let original = checked(invoke(dir, OWNER, &["receive", id], None));
    assert_eq!(original["state"], "running");
    assert_eq!(original["owner"], OWNER);
    assert_eq!(original["deadline"], r["deadline_ms"]);
    assert_eq!(checked(submit(&r))["job"], id);
    assert!(!invoke(dir, OTHER, &["submit"], Some(&r)).status.success());
    let mut changed = r.clone();
    changed["prompt"] = json!("changed");
    let conflict = submit(&changed);
    assert!(!conflict.status.success());
    fs::write(dir.join("release"), "").unwrap();
    let report = settled(dir, id);
    assert_eq!(report["state"], "finished");
    assert!(report["report"].as_str().unwrap().contains("hold-race"));
    assert_eq!(checked(invoke(dir, OWNER, &["run"], Some(&r))), report);
    removal(dir, id, &report);
    assert!(!submit(&r).status.success());
    assert_eq!(starts(dir) - before, 1);
    println!("A03 {replies} receipts, 1 worker, changed and post-removal replays rejected");
}

fn removal(dir: &Path, id: &str, report: &Value) {
    fs::write(dir.join("unrelated"), "keep").unwrap();
    let call = |args: &[&str]| invoke(dir, OWNER, args, None);
    assert!(!call(&["remove", id]).status.success());
    assert!(!call(&["ack", id, "blocked"]).status.success());
    assert!(
        !invoke(dir, OTHER, &["ack", id, "finished"], None)
            .status
            .success()
    );
    assert_eq!(checked(call(&["receive", id])), *report);
    assert!(call(&["ack", id, "finished"]).status.success());
    let acked = checked(call(&["receive", id]));
    assert!(acked["events"][0]["ack"].is_number());
    for _ in 1..=2 {
        let out = call(&["remove", id]);
        assert!(out.status.success(), "{out:?}");
        let read = call(&["receive", id]);
        if read.status.success() {
            assert!(checked(read)["report"].is_null());
        }
    }
    assert_eq!(fs::read_to_string(dir.join("unrelated")).unwrap(), "keep");
    let journal = rusqlite::Connection::open(dir.join("prototype.sqlite3")).unwrap();
    let removed: bool = journal
        .query_row(
            "SELECT state='removed' AND report IS NULL AND session IS NULL AND digest IS NOT NULL
         AND NOT EXISTS (SELECT 1 FROM notices WHERE job=jobs.job) FROM jobs WHERE job=?",
            [id],
            |row| row.get(0),
        )
        .unwrap();
    assert!(removed);
    println!(
        "A12 live, foreign and unacknowledged removal rejected, acknowledged removal idempotent"
    );
}

fn overlap(dir: &Path) {
    let labels = ["one", "two", "three", "four"];
    let mut ids = Vec::new();
    for (i, label) in labels.iter().enumerate() {
        let r = background(request(i as u8 + 30, &format!("hold-{label}")));
        let receipt = checked(invoke(dir, OWNER, &["submit"], Some(&r)));
        assert_eq!(receipt["job"], r["job"]);
        ids.push(r["job"].as_str().unwrap().to_owned());
    }
    wait_for(|| labels.iter().all(|name| dir.join(name).exists()));
    let mut fifth = background(request(34, "fifth"));
    fifth["concurrency"] = json!(8);
    assert!(
        !invoke(dir, OWNER, &["submit"], Some(&fifth))
            .status
            .success()
    );
    assert_eq!(starts(dir), 4);
    let first = &ids[0];
    assert_eq!(checked(invoke(dir, OTHER, &["pending"], None)), json!([]));
    for op in ["receive", "cancel", "remove"] {
        assert!(!invoke(dir, OTHER, &[op, first], None).status.success());
    }
    assert!(
        !invoke(dir, OWNER, &["remove", first], None)
            .status
            .success()
    );
    assert!(
        invoke(dir, OWNER, &["cancel", first], None)
            .status
            .success()
    );
    assert_eq!(settled(dir, first)["state"], "cancelled");
    let mut tighter = background(request(35, "tighter"));
    tighter["concurrency"] = json!(3);
    assert!(
        !invoke(dir, OWNER, &["submit"], Some(&tighter))
            .status
            .success()
    );
    assert_eq!(
        checked(invoke(dir, OWNER, &["run"], Some(&fifth)))["state"],
        "finished"
    );
    fs::write(dir.join("release"), "").unwrap();
    for id in &ids[1..] {
        assert_eq!(settled(dir, id)["state"], "finished");
    }
    assert_eq!(starts(dir), 5);
    println!("A04 four workers overlapped, both caps enforced, cancellation freed one slot");
}

fn conflicts(dir: &Path) {
    let mut first = background(request(40, "hold-writer1"));
    first["writes"] = json!([dir.join("shared"), dir.join("output")]);
    let mut go = background(request(41, "hold-go1"));
    go["model"] = json!("opencode-go/glm-5.4");
    for r in [&first, &go] {
        assert_eq!(
            checked(invoke(dir, OWNER, &["submit"], Some(r)))["job"],
            r["job"]
        );
    }
    wait_for(|| dir.join("writer1").exists() && dir.join("go1").exists());
    let mut second = background(request(42, "hold-writer2"));
    for path in [
        dir.join("SHARED"),
        dir.join("output/nested"),
        dir.to_owned(),
        dir.parent().unwrap().join("outside"),
        "relative".into(),
    ] {
        second["writes"] = json!([path]);
        assert!(
            !invoke(dir, OTHER, &["submit"], Some(&second))
                .status
                .success(),
            "{path:?}"
        );
    }
    second["writes"] = json!([dir.join("shared")]);
    let mut other_go = background(request(43, "hold-go2"));
    other_go["model"] = json!("opencode-go/other");
    assert!(
        !invoke(dir, OTHER, &["submit"], Some(&other_go))
            .status
            .success()
    );
    assert_eq!(starts(dir), 2);
    assert!(!dir.join("writer2").exists() && !dir.join("go2").exists());
    fs::write(dir.join("release"), "").unwrap();
    for r in [&first, &go] {
        assert_eq!(
            settled(dir, r["job"].as_str().unwrap())["state"],
            "finished"
        );
    }
    for r in [&second, &other_go] {
        assert_eq!(
            checked(invoke(dir, OTHER, &["run"], Some(r)))["state"],
            "finished"
        );
    }
    assert_eq!(starts(dir), 4);
    assert_eq!(
        fs::read_to_string(dir.join("shared")).unwrap(),
        "writer1\nwriter2\n"
    );
    println!(
        "A04 write paths and Go serialized across threads, conflicts released after settlement"
    );
}

fn retries(dir: &Path) {
    let run = |r: &Value| invoke(dir, OWNER, &["run"], Some(r));
    let prior = request(50, "retry");
    let failure = checked(run(&prior));
    assert_eq!(failure["state"], "failed");
    assert_eq!(failure["reason"], "provider unavailable");
    assert!(failure["settled"].is_number());
    let mut retry = prior.clone();
    retry["job"] = json!(format!("{:032x}", 51));
    retry["retry_of"] = prior["job"].clone();
    retry["model"] = json!("fixture/replacement");
    assert!(!run(&retry).status.success());
    retry["no_effects"] = json!(true);
    assert!(!invoke(dir, OTHER, &["run"], Some(&retry)).status.success());
    for (key, value) in [
        ("job", prior["job"].clone()),
        (
            "deadline_ms",
            json!(prior["deadline_ms"].as_i64().unwrap() + 100),
        ),
        ("prompt", json!("different")),
        ("writes", json!([dir.join("unrelated")])),
    ] {
        let mut invalid = retry.clone();
        invalid[key] = value;
        assert!(!run(&invalid).status.success(), "{key}");
    }
    assert_eq!(starts(dir), 1);
    let outcome = checked(run(&retry));
    assert_eq!(outcome["state"], "finished");
    assert_eq!(outcome["deadline"], prior["deadline_ms"]);
    assert_eq!(outcome["model"], retry["model"]);
    assert_eq!(checked(run(&retry)), outcome);
    retry["job"] = json!(format!("{:032x}", 52));
    assert!(!run(&retry).status.success());
    retry["retry_of"] = outcome["job"].clone();
    assert!(!run(&retry).status.success());
    let generic = request(53, "generic");
    assert_eq!(checked(run(&generic))["reason"], "provider error");
    let mut unsafe_retry = generic.clone();
    unsafe_retry["job"] = json!(format!("{:032x}", 54));
    unsafe_retry["retry_of"] = generic["job"].clone();
    unsafe_retry["no_effects"] = json!(true);
    assert!(!run(&unsafe_retry).status.success());
    assert_eq!(starts(dir), 3);
    let journal = rusqlite::Connection::open(dir.join("prototype.sqlite3")).unwrap();
    let within_budget: bool = journal
        .query_row(
            "SELECT child.budget_tick<=parent.budget_tick FROM jobs child
         JOIN jobs parent ON child.retry_of=parent.job",
            [],
            |row| row.get(0),
        )
        .unwrap();
    assert!(within_budget);
    assert_eq!(
        journal
            .execute(
                "UPDATE jobs SET retry_of=NULL WHERE retry_of IS NOT NULL",
                []
            )
            .unwrap(),
        1
    );
    retry["retry_of"] = prior["job"].clone();
    rejected(run(&retry), "admission integrity check failed");
    assert_eq!(starts(dir), 3);
    println!(
        "A08 one approved retry consumed the original budget, generic errors and forks denied"
    );
}

fn job_classes(dir: &Path) {
    for (n, (class, seconds)) in [("routine", 600), ("complex", 600), ("difficult", 600)]
        .into_iter()
        .enumerate()
    {
        let mut r = request(90 + n as u8, "budget");
        let now = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_millis() as u64;
        r["job_class"] = json!(class);
        r["deadline_ms"] = json!(now + (seconds + 10) * 1000u64);
        rejected(invoke(dir, OWNER, &["run"], Some(&r)), "invalid_deadline:");
        r["deadline_ms"] = json!(now + (seconds - 2) * 1000u64);
        let mut mismatched = r.clone();
        mismatched["job_class"] = json!(if n == 0 { "difficult" } else { "routine" });
        rejected(
            execute(dir, OWNER, &["run"], Some(&r), |c| {
                auth::authorize(c, &mismatched)
            }),
            "request_mismatch:",
        );
        assert_eq!(
            checked(invoke(dir, OWNER, &["run"], Some(&r)))["state"],
            "finished"
        );
    }
    assert_eq!(starts(dir), 3);
    println!("PASS authorized class limits and mismatched grants");
}

fn background_notices(dir: &Path) {
    let before = starts(dir);
    let missing = request(60, "missing notice");
    rejected(
        invoke(dir, OWNER, &["submit"], Some(&missing)),
        "notify_required:",
    );
    let supervised = invoke(dir, OWNER, &["supervise"], Some(&missing));
    assert!(!supervised.status.success(), "{supervised:?}");
    assert!(supervised.stderr.is_empty(), "{supervised:?}");
    assert!(
        String::from_utf8_lossy(&supervised.stdout).starts_with("{\"error\":\"notify_required:"),
        "{supervised:?}"
    );
    assert_eq!(starts(dir), before);
    assert!(!dir.join("prototype.sqlite3").exists());
    assert_eq!(checked(invoke(dir, OWNER, &["pending"], None)), json!([]));
    assert!(
        !invoke(
            dir,
            OWNER,
            &["receive", missing["job"].as_str().unwrap()],
            None
        )
        .status
        .success()
    );
    let configured = background(missing);
    let receipt = checked(invoke(dir, OWNER, &["submit"], Some(&configured)));
    assert_eq!(receipt["job"], configured["job"]);
    let id = configured["job"].as_str().unwrap();
    let report = settled(dir, id);
    assert_eq!(report["state"], "finished");
    assert_eq!(report["events"].as_array().unwrap().len(), 1);
    assert_eq!(report["events"][0]["delivery"], "accepted");
    assert_eq!(starts(dir), before + 1);
    println!(
        "Background submit and supervise reject missing notices before reservation or launch; configured submit delivers its notice"
    );
}

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    if matches!(args.first().map(String::as_str), Some("run" | "--print")) {
        return worker(&args);
    }
    if args.first().map(String::as_str) == Some("queue") {
        assert_eq!(args.len(), 6);
        assert_eq!(args[2], OWNER);
        assert_eq!(args[5], "--resume");
        return;
    }
    for probe in [
        admission,
        duplicates,
        overlap,
        conflicts,
        retries,
        job_classes,
        background_notices,
    ] {
        let dir = tempfile::Builder::new()
            .prefix("admission λ ")
            .tempdir()
            .unwrap();
        probe(dir.path());
    }
}
