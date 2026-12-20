//! A07/A08. Compile the supervisor against a test clock and an instrumented
//! Windows Tree. This test runs one scenario per process, never sets the OS clock
//! and never injects code or flags into the shipped executable.
#![allow(dead_code, unused_imports)]
#[path = "../src/contract.rs"]
mod contract;
#[path = "../src/dialog.rs"]
mod dialog;
use contract::{Request, monotonic, sha256, valid_id};
#[path = "../src/harness/mod.rs"]
mod harness;
#[path = "../src/store.rs"]
mod store;
#[path = "../src/supervisor.rs"]
mod supervisor;
#[path = "../src/trace.rs"]
mod trace;
#[path = "../src/process.rs"]
mod windows;
use std::{
    env, fs, io,
    path::{Path, PathBuf},
    process::Command,
    sync::atomic::{AtomicI64, Ordering},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
type Result<T> = std::result::Result<T, Box<dyn std::error::Error + Send + Sync>>;
fn pin_cli(_: &Path) -> Result<fs::File> {
    unreachable!("boundary probes disable notifications")
}
const JOB: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const THREAD: &str = "aaaaaaaa-0000-4000-8000-000000000000";
static OFFSET: AtomicI64 = AtomicI64::new(0);
fn now() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis() as i64
        + OFFSET.load(Ordering::SeqCst)
}
fn scenario() -> String {
    env::args().nth(1).unwrap()
}

mod process {
    use super::*;
    pub use windows::Pipes;
    pub struct Tree(windows::Tree);
    impl Tree {
        pub fn pid(&self) -> u32 {
            self.0.pid()
        }
        pub fn create(
            path: &Path,
            args: &[String],
            vars: &[(String, String)],
        ) -> io::Result<(Self, Pipes)> {
            if scenario() == "create-error" {
                return Err(io::Error::other("create"));
            }
            let (tree, pipes) = windows::Tree::create(path, args, vars)?;
            if scenario() == "while-suspended" {
                thread::sleep(Duration::from_millis(450));
            }
            if scenario() == "cancel-before-resume" {
                let db = store::Store::open(Path::new("."), THREAD, JOB).unwrap();
                db.cancel().unwrap();
                db.cancel().unwrap();
            }
            Ok((Self(tree), pipes))
        }
        pub fn resume(&self) -> io::Result<()> {
            if scenario() == "resume-error" {
                return Err(io::Error::other("resume"));
            }
            self.0.resume()?;
            match scenario().as_str() {
                "backward" => OFFSET.store(-3600000, Ordering::SeqCst),
                "forward" => OFFSET.store(3600000, Ordering::SeqCst),
                "late" => thread::sleep(Duration::from_millis(650)),
                "after-resume" => return Err(io::Error::other("after resume")),
                _ => {}
            }
            Ok(())
        }
        pub fn exit(&self) -> io::Result<Option<u32>> {
            self.0.exit()
        }
        pub fn settle(&self) -> io::Result<()> {
            self.0.settle()?;
            if scenario() == "unconfirmed" {
                return Err(io::Error::other("lost proof"));
            }
            Ok(())
        }
    }
}
fn worker() {
    fs::write("started", "1").unwrap();
    match env::args().next_back().unwrap().as_str() {
        "late" => thread::sleep(Duration::from_millis(400)),
        "unconfirmed" => {}
        _ => thread::sleep(Duration::from_secs(5)),
    }
    println!(r#"{{"type":"step_start","sessionID":"synthetic"}}"#);
    println!(r#"{{"type":"text","part":{{"text":"candidate"}}}}"#);
    println!(r#"{{"type":"step_finish","part":{{"reason":"stop"}}}}"#);
}

fn check(case: &str) -> Result<()> {
    let dir = Path::new(".");
    let db = store::Store::open(dir, THREAD, JOB)?;
    let observer = store::Store::open(dir, THREAD, JOB)?;
    let req = Request {
        job_class: Default::default(),
        job: JOB.into(),
        harness: harness::Harness::Opencode,
        program: env::current_exe()?,
        model: "fixture/model".into(),
        effort: "max".into(),
        deadline_ms: now() + 300,
        prompt: case.into(),
        notify: false,
        interactive: false,
        continue_from: None,
        concurrency: 4,
        writes: vec![],
        retry_of: None,
        no_effects: false,
    };
    let start = Instant::now();
    supervisor::run(req, db, dir, THREAD, None, true)?;
    let elapsed = start.elapsed().as_millis();
    let report = observer.receive()?;
    let started = Path::new("started").exists();
    let expected = match case {
        "forward" | "backward" | "while-suspended" | "late" => "timed-out",
        "cancel-before-resume" => "cancelled",
        _ => "unknown",
    };
    assert_eq!(report["state"], expected, "{case}");
    assert_eq!(report["settled"].is_null(), expected == "unknown");
    if matches!(
        case,
        "cancel-before-resume" | "while-suspended" | "create-error" | "resume-error"
    ) {
        assert!(!started)
    }
    if case == "backward" {
        assert!(started && (290..1500).contains(&elapsed))
    }
    if case == "forward" {
        assert!(elapsed < 300)
    }
    if case == "late" {
        assert_eq!(report["report"], "candidate");
        assert_eq!(report["code"], 0)
    }
    if case == "cancel-before-resume" {
        observer.cancel()?;
        assert_eq!(report, observer.receive()?);
    }
    println!("{case} -> {expected} in {elapsed} ms, worker entered={started}");
    Ok(())
}
// Ensure an otherwise complete step cannot absorb trailing text.
fn check_order_and_role() {
    for (label, events) in [
        (
            "post-stop",
            [
                r#"{"type":"step_finish","part":{"reason":"stop"}}"#,
                r#"{"type":"text","part":{"text":"late"}}"#,
            ],
        ),
        (
            "wrong-role",
            [
                r#"{"type":"text","role":"user","part":{"text":"BLOCKED: fake"}}"#,
                r#"{"type":"step_finish","part":{"reason":"stop"}}"#,
            ],
        ),
    ] {
        let mut e = harness::Evidence::default();
        e.event(
            harness::Harness::Opencode,
            br#"{"type":"step_start","sessionID":"fixture"}"#,
        );
        if label == "post-stop" {
            e.event(
                harness::Harness::Opencode,
                br#"{"type":"text","part":{"text":"answer"}}"#,
            );
        }
        e.event(harness::Harness::Opencode, events[0].as_bytes());
        if label == "post-stop" {
            assert!(e.complete && e.error.is_none())
        }
        e.event(harness::Harness::Opencode, events[1].as_bytes());
        assert!(!e.complete && !e.blocked() && e.error.is_some(), "{label}");
        println!(
            "A05 {label} complete={} blocked={} error={:?}",
            e.complete,
            e.blocked(),
            e.error
        );
    }
}

fn main() -> Result<()> {
    match env::args().nth(1).as_deref() {
        Some("run") => {
            worker();
            return Ok(());
        }
        Some(case) => return check(case),
        None => {}
    }
    check_order_and_role();
    for case in [
        "create-error",
        "resume-error",
        "after-resume",
        "unconfirmed",
        "cancel-before-resume",
        "while-suspended",
        "forward",
        "backward",
        "late",
    ] {
        let tmp = tempfile::tempdir()?;
        assert!(
            Command::new(env::current_exe()?)
                .arg(case)
                .current_dir(tmp.path())
                .status()?
                .success(),
            "{case}"
        );
    }
    Ok(())
}
