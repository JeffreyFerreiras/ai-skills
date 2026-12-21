//! Multi-call peer for the boundary suite. With a scenario argument it
//! compiles the supervisor against a test clock and an instrumented Windows
//! Tree in its workspace; as `run` it impersonates the OpenCode provider and
//! holds the deadline until the scenario decides it may answer. Neither mode
//! sets the OS clock or injects code or flags into the shipped executable.
/// Included whole; `start_budget` is only reachable through the CLI.
#[allow(dead_code, unused_imports)]
#[path = "../src/contract.rs"]
mod contract;
/// Included whole; its test helpers are never run in this harnessless peer.
#[allow(dead_code, unused_imports)]
#[path = "../src/dialog.rs"]
mod dialog;
/// Included whole; provider probing belongs to the CLI.
#[allow(dead_code, unused_imports)]
#[path = "../src/harness/mod.rs"]
mod harness;
/// Included whole; claim, ack, and recovery belong to the CLI.
#[allow(dead_code, unused_imports)]
#[path = "../src/store.rs"]
mod store;
#[allow(dead_code, unused_imports)]
#[path = "../src/supervisor.rs"]
mod supervisor;
#[allow(dead_code, unused_imports)]
#[path = "../src/trace.rs"]
mod trace;
#[allow(dead_code, unused_imports)]
#[path = "../src/process.rs"]
mod windows;
#[path = "boundaries.rs"]
mod common;

use common::{
    AFTER_RESUME, BACKWARD, CANCEL_BEFORE_RESUME, CREATE_ERROR, FORWARD, LATE, ORDER_ROLE,
    RESUME_ERROR, UNCONFIRMED, WHILE_SUSPENDED,
};
use contract::{Request, monotonic, sha256, valid_id};
use std::{
    env, fs, io,
    path::Path,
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
            if scenario() == CREATE_ERROR {
                return Err(io::Error::other("create"));
            }
            let (tree, pipes) = windows::Tree::create(path, args, vars)?;
            if scenario() == WHILE_SUSPENDED {
                thread::sleep(Duration::from_millis(450));
            }
            if scenario() == CANCEL_BEFORE_RESUME {
                let db = store::Store::open(Path::new("."), THREAD, JOB).unwrap();
                db.cancel().unwrap();
                db.cancel().unwrap();
            }
            Ok((Self(tree), pipes))
        }
        pub fn resume(&self) -> io::Result<()> {
            if scenario() == RESUME_ERROR {
                return Err(io::Error::other("resume"));
            }
            self.0.resume()?;
            match scenario().as_str() {
                BACKWARD => OFFSET.store(-3600000, Ordering::SeqCst),
                FORWARD => OFFSET.store(3600000, Ordering::SeqCst),
                LATE => thread::sleep(Duration::from_millis(650)),
                AFTER_RESUME => return Err(io::Error::other("after resume")),
                _ => {}
            }
            Ok(())
        }
        pub fn exit(&self) -> io::Result<Option<u32>> {
            self.0.exit()
        }
        pub fn settle(&self) -> io::Result<()> {
            self.0.settle()?;
            if scenario() == UNCONFIRMED {
                return Err(io::Error::other("lost proof"));
            }
            Ok(())
        }
    }
}
fn worker() {
    fs::write("started", "1").unwrap();
    match env::args().next_back().unwrap().as_str() {
        LATE => thread::sleep(Duration::from_millis(400)),
        UNCONFIRMED => {}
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
        FORWARD | BACKWARD | WHILE_SUSPENDED | LATE => "timed-out",
        CANCEL_BEFORE_RESUME => "cancelled",
        _ => "unknown",
    };
    assert_eq!(report["state"], expected, "{case}");
    assert_eq!(report["settled"].is_null(), expected == "unknown");
    if matches!(
        case,
        CANCEL_BEFORE_RESUME | WHILE_SUSPENDED | CREATE_ERROR | RESUME_ERROR
    ) {
        assert!(!started)
    }
    if case == BACKWARD {
        assert!(started && (290..1500).contains(&elapsed))
    }
    if case == FORWARD {
        assert!(elapsed < 300)
    }
    if case == LATE {
        assert_eq!(report["report"], "candidate");
        assert_eq!(report["code"], 0)
    }
    if case == CANCEL_BEFORE_RESUME {
        observer.cancel()?;
        assert_eq!(report, observer.receive()?);
    }
    Ok(())
}

/// An otherwise complete step cannot absorb trailing text.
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
    }
}

fn main() -> Result<()> {
    match env::args().nth(1).as_deref() {
        Some("run") => worker(),
        Some(ORDER_ROLE) => check_order_and_role(),
        Some(case) => check(case)?,
        None => {}
    }
    Ok(())
}
