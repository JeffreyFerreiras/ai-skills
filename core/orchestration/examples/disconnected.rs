//! A14. Run a real local queue command against an empty, disconnected profile.
//! A random nonexistent thread prevents injection into a real conversation.
#[path = "../support/auth.rs"]
mod auth;
#[path = "acceptance/meter.rs"]
mod meter;
use serde_json::{Value, json};
use std::{
    env, fs,
    io::Write,
    path::PathBuf,
    process::{Command, Stdio},
    time::{SystemTime, UNIX_EPOCH},
};

fn main() {
    let cli = PathBuf::from(
        env::args_os()
            .nth(1)
            .expect("disconnected ABSOLUTE_CODEX_EXE"),
    );
    assert!(cli.is_absolute() && cli.is_file());
    let dir = tempfile::tempdir().unwrap();
    let home = dir.path();
    let driver = env::current_exe().unwrap();
    let bin = driver.parent().unwrap();
    let engine = bin.parent().unwrap().join("orchestrator.exe");
    let worker = bin.join("acceptance.exe");
    assert!(engine.is_file() && worker.is_file());
    fs::write(home.join("case"), "done").unwrap();
    let now = SystemTime::now().duration_since(UNIX_EPOCH).unwrap();
    let job = format!("{:032x}", now.as_nanos());
    let owner = format!("00000000-0000-4000-8000-{}", &job[20..]);
    let request = json!({"job":job,"harness":"opencode","program":worker,"prompt":"fixture",
        "model":"opencode-go/glm-5.4","effort":"max","notify":true,"deadline_ms":now.as_millis() as u64+30000});
    let isolated = || {
        let mut c = Command::new(&engine);
        c.current_dir(home)
            .env_clear()
            .env("ORCHESTRATOR_STATE", home)
            .env("ORCHESTRATOR_CODEX", &cli)
            .env("CODEX_THREAD_ID", &owner)
            .env("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")
            .env("SystemRoot", env::var_os("SystemRoot").unwrap());
        for name in [
            "CODEX_HOME",
            "HOME",
            "USERPROFILE",
            "TEMP",
            "TMP",
            "APPDATA",
            "LOCALAPPDATA",
        ] {
            c.env(name, home);
        }
        c
    };
    let mut cmd = isolated();
    auth::authorize(&mut cmd, &request);
    let meter = meter::Meter::begin().unwrap();
    let mut p = cmd
        .arg("run")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    p.stdin
        .take()
        .unwrap()
        .write_all(request.to_string().as_bytes())
        .unwrap();
    let out = p.wait_with_output().unwrap();
    assert!(out.status.success());
    let stats = meter.finish().unwrap();
    let check = |args: &[&str]| {
        let out = isolated().args(args).output().unwrap();
        assert!(out.status.success());
        serde_json::from_slice::<Value>(&out.stdout).unwrap()
    };
    let v = check(&["receive", &job]);
    assert_eq!(v, serde_json::from_slice::<Value>(&out.stdout).unwrap());
    let event = &v["events"][0];
    println!(
        "{}",
        json!({"state":v["state"],"report":v["report"],"delivery":event["delivery"],
        "warning":event["warning"],"processes":stats["processes"],"active_end":stats["active_end"]})
    );
    assert_eq!(v["state"], "finished");
    assert_eq!(v["report"], "BOXES-12");
    assert_eq!(v["owner"], owner);
    assert_eq!(v["events"].as_array().unwrap().len(), 1);
    assert_eq!(event["delivery"], "uncertain");
    assert_eq!(event["warning"], "diagnostic");
    assert_eq!(check(&["pending"]).as_array().unwrap().len(), 1);
    assert_eq!(stats["active_end"], 0);
}
