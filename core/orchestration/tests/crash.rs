//! Crash only a foreground supervisor started here. All worker and queue calls
//! lead back to this test binary in a fresh, private journal directory.
#[path = "../support/auth.rs"]
mod auth;

use serde_json::{Value, json};
use std::{
    env, fs,
    io::Write,
    os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle},
    process::{self, Child, Command, Stdio},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
use windows_sys::Win32::{
    Foundation::{WAIT_OBJECT_0, WAIT_TIMEOUT},
    System::Threading::{OpenProcess, PROCESS_SYNCHRONIZE, WaitForSingleObject},
};

const OWNER: &str = "11111111-2222-4333-8444-555555555555";
const OTHER: &str = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const JOB: &str = "123456789abcdef0123456789abcdef0";

fn started(role: &str) {
    let mut file = fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(role)
        .unwrap();
    writeln!(file, "{}", process::id()).unwrap();
}

fn fixture(args: &[String]) {
    match args[0].as_str() {
        "run" => {
            started("worker");
            if args.last().unwrap() == "hang" {
                Command::new(env::current_exe().unwrap())
                    .arg("descendant")
                    .spawn()
                    .unwrap()
                    .wait()
                    .unwrap();
                return;
            }
            println!("{}", json!({"type":"step_start","sessionID":"session"}));
            println!("{}", json!({"type":"text","part":{"text":"verified"}}));
            println!("{}", json!({"type":"step_finish","part":{"reason":"stop"}}));
            return;
        }
        "descendant" => started("descendant"),
        "queue" => {
            assert_eq!(args[2], OWNER);
            assert!(args[4].contains(JOB));
            started("queue");
        }
        _ => unreachable!(),
    }
    // Bound fixture lifetime even if the engine fails to contain the tree.
    thread::sleep(Duration::from_secs(30));
}

struct Trial {
    dir: tempfile::TempDir,
    request: Value,
}

impl Trial {
    fn new(prompt: &str, notify: bool) -> Self {
        let deadline =
            SystemTime::now().duration_since(UNIX_EPOCH).unwrap() + Duration::from_secs(30);
        Self {
            dir: tempfile::tempdir().unwrap(),
            request: json!({
                "job": JOB, "harness": "opencode", "program": env::current_exe().unwrap(),
                "model": "fixture/model", "effort": "max", "deadline_ms": deadline.as_millis(),
                "prompt": prompt, "notify": notify
            }),
        }
    }

    fn command(&self, owner: &str) -> Command {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_orchestrator"));
        cmd.current_dir(self.dir.path())
            .env("PATH", self.dir.path())
            .env("CODEX_THREAD_ID", owner)
            .env("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")
            .env("ORCHESTRATOR_CODEX", env::current_exe().unwrap())
            .env("ORCHESTRATOR_STATE", self.dir.path());
        cmd
    }

    fn run(&self) -> Supervisor {
        let mut cmd = self.command(OWNER);
        cmd.arg("run").stdin(Stdio::piped());
        auth::authorize(&mut cmd, &self.request);
        let mut child = Supervisor(cmd.spawn().unwrap());
        serde_json::to_writer(child.0.stdin.take().unwrap(), &self.request).unwrap();
        child
    }

    fn read(&self, owner: &str, args: &[&str]) -> Value {
        let out = self.command(owner).args(args).output().unwrap();
        assert!(out.status.success(), "{args:?}: {out:?}");
        serde_json::from_slice(&out.stdout).unwrap()
    }

    fn receive(&self) -> Value {
        self.read(OWNER, &["receive", JOB])
    }

    fn ack(&self, kind: &str) {
        let out = self
            .command(OWNER)
            .args(["ack", JOB, kind])
            .output()
            .unwrap();
        assert!(out.status.success(), "{out:?}");
    }

    fn assert_retained(&self) {
        let before = self.receive();
        let out = self.command(OWNER).args(["remove", JOB]).output().unwrap();
        assert!(!out.status.success(), "{out:?}");
        assert_eq!(self.receive(), before);
    }

    fn launches(&self, role: &str) -> String {
        fs::read_to_string(self.dir.path().join(role)).unwrap_or_default()
    }

    fn observe(&self, role: &str) -> OwnedHandle {
        let start = Instant::now();
        loop {
            if let Some(pid) = self.launches(role).strip_suffix('\n') {
                // SAFETY: request only wait access and own the returned handle
                // before the crash so a reused PID cannot affect the result.
                unsafe {
                    let handle = OpenProcess(PROCESS_SYNCHRONIZE, 0, pid.parse().unwrap());
                    assert!(!handle.is_null(), "{}", std::io::Error::last_os_error());
                    return OwnedHandle::from_raw_handle(handle);
                }
            }
            assert!(start.elapsed() < Duration::from_secs(6), "{role} missing");
            thread::sleep(Duration::from_millis(10));
        }
    }
}

struct Supervisor(Child);

impl Supervisor {
    fn crash(mut self, fixtures: &[OwnedHandle]) {
        for handle in fixtures {
            // SAFETY: the fixture handles remain owned throughout both waits.
            assert_eq!(
                unsafe { WaitForSingleObject(handle.as_raw_handle(), 0) },
                WAIT_TIMEOUT
            );
        }
        self.0.kill().unwrap();
        assert!(!self.0.wait().unwrap().success());
        for handle in fixtures {
            assert_eq!(
                unsafe { WaitForSingleObject(handle.as_raw_handle(), 2000) },
                WAIT_OBJECT_0
            );
        }
    }
}

impl Drop for Supervisor {
    fn drop(&mut self) {
        // Also contain the test when an assertion fails before crash().
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

fn unchanged(t: &Trial, owner: &str) {
    assert_eq!(
        t.read(owner, &["recover"]),
        json!({"unknown": [], "uncertain": [], "unverified": []})
    );
}

fn crash_running() {
    let t = Trial::new("hang", false);
    let supervisor = t.run();
    let tree = [t.observe("worker"), t.observe("descendant")];
    unchanged(&t, OWNER);
    assert_eq!(t.receive()["state"], "running");
    t.assert_retained();
    supervisor.crash(&tree);

    unchanged(&t, OTHER);
    assert_eq!(t.receive()["state"], "running");
    assert_eq!(t.read(OWNER, &["recover"])["unknown"], json!([JOB]));
    let recovered = t.receive();
    assert_eq!(recovered["state"], "unknown");
    assert!(recovered["settled"].is_null());
    assert_eq!(recovered["events"][0]["kind"], "unknown");
    assert_eq!(recovered["events"][0]["delivery"], "pending");
    assert_eq!(t.read(OWNER, &["pending"])[0]["job"], JOB);
    assert!(!t.run().0.wait().unwrap().success());
    unchanged(&t, OWNER);
    assert_eq!(t.receive(), recovered);
    t.ack("unknown");
    t.assert_retained();
    assert_eq!(t.read(OWNER, &["pending"])[0]["state"], "unknown");
    assert_eq!(t.launches("worker").lines().count(), 1);
}

fn crash_sending(acknowledged: bool) {
    let t = Trial::new("finish", true);
    let supervisor = t.run();
    let queue = t.observe("queue");
    if acknowledged {
        t.ack("finished");
    }
    t.assert_retained();
    unchanged(&t, OWNER);
    let mut report = t.receive();
    assert_eq!(report["state"], "finished");
    assert_eq!(report["report"], "verified");
    assert_eq!(report["events"][0]["delivery"], "sending");
    assert!(report["events"][0]["queue_ms"].is_i64());
    assert_eq!(report["events"][0]["ack"].is_i64(), acknowledged);
    supervisor.crash(&[queue]);

    unchanged(&t, OTHER);
    assert_eq!(t.receive(), report);
    assert_eq!(
        t.read(OWNER, &["recover"])["uncertain"],
        json!([{"job": JOB, "kind": "finished"}])
    );
    report["events"][0]["delivery"] = json!("uncertain");
    unchanged(&t, OWNER);
    assert_eq!(t.receive(), report);
    let pending = t.read(OWNER, &["pending"]);
    if acknowledged {
        assert_eq!(pending, json!([]));
    } else {
        assert_eq!(pending[0]["job"], JOB);
        t.ack("finished");
    }
    t.assert_retained();
    assert_eq!(t.launches("queue").lines().count(), 1);
    assert_eq!(t.launches("worker").lines().count(), 1);
}

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    if matches!(
        args.first().map(String::as_str),
        Some("run" | "queue" | "descendant")
    ) {
        return fixture(&args);
    }
    crash_running();
    crash_sending(false);
    crash_sending(true);
    println!(
        "PASS supervisor crash, tree containment, thread isolation, recovery and cleanup refusal for live, unknown and uncertain jobs"
    );
}
