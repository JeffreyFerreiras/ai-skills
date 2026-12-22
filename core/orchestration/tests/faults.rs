//! Black-box fault probes. Workers and callbacks run only the faults-peer binary.
#[path = "../support/auth.rs"]
mod auth;
#[path = "../support/faults.rs"]
mod common;

use common::{JOB, OWNER};
use rusqlite::{Connection, ErrorCode};
use serde_json::{Value, json};
use std::{
    fs,
    io::Write,
    os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle},
    process::{Child, Command, Output, Stdio},
    sync::{Barrier, Mutex, MutexGuard},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
use windows_sys::Win32::{
    Foundation::{WAIT_OBJECT_0, WAIT_TIMEOUT},
    System::Threading::{OpenProcess, PROCESS_SYNCHRONIZE, WaitForSingleObject},
};

const OTHER: &str = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const DB: &str = "prototype.sqlite3";
const TOKENS: [&str; 2] = [
    "11111111111111111111111111111111",
    "22222222222222222222222222222222",
];

static SERIAL: Mutex<()> = Mutex::new(());

fn serial() -> MutexGuard<'static, ()> {
    SERIAL.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
}

fn now() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis()
}

fn checked(out: Output) -> Value {
    assert!(out.status.success(), "{out:?}");
    serde_json::from_slice(&out.stdout).unwrap()
}

fn rejected(out: Output) {
    assert!(!out.status.success() && out.stdout.is_empty(), "{out:?}");
}

fn rejected_for(out: Output, reason: &str) {
    assert!(
        String::from_utf8_lossy(&out.stderr).starts_with(reason),
        "{out:?}"
    );
    rejected(out);
}

fn launch(cmd: &mut Command, request: &Value) -> Child {
    let mut child = cmd
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    serde_json::to_writer(child.stdin.take().unwrap(), request).unwrap();
    child
}

struct Trial(tempfile::TempDir);

impl Trial {
    fn new() -> Self {
        Self(tempfile::tempdir().unwrap())
    }

    fn command(&self, args: &[&str]) -> Command {
        let dir = self.0.path();
        let mut command = Command::new(env!("CARGO_BIN_EXE_orchestrator"));
        command
            .args(args)
            .current_dir(dir)
            .env("PATH", dir)
            .env("ORCHESTRATOR_STATE", dir)
            .env("CODEX_THREAD_ID", OWNER)
            .env("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")
            .env("ORCHESTRATOR_CODEX", env!("CARGO_BIN_EXE_faults-peer"));
        command
    }

    fn read(&self, args: &[&str]) -> Value {
        checked(self.command(args).output().unwrap())
    }

    fn expect_rejection(&self, args: &[&str]) {
        rejected(self.command(args).output().unwrap());
    }

    fn succeed(&self, args: &[&str]) {
        let out = self.command(args).output().unwrap();
        assert!(out.status.success(), "{args:?}: {out:?}");
    }

    fn db(&self) -> Connection {
        assert_eq!(self.read(&["pending"]), json!([]));
        Connection::open(self.0.path().join(DB)).unwrap()
    }

    fn start(&self, request: &Value) -> Child {
        let mut cmd = self.command(&["run"]);
        auth::authorize(&mut cmd, request);
        launch(&mut cmd, request)
    }

    fn run(&self, request: &Value) -> Output {
        self.start(request).wait_with_output().unwrap()
    }

    fn count(&self, name: &str) -> usize {
        fs::read_to_string(self.0.path().join(name))
            .unwrap_or_default()
            .lines()
            .count()
    }

    fn observe(&self, name: &str) -> OwnedHandle {
        let start = Instant::now();
        loop {
            if let Ok(s) = fs::read_to_string(self.0.path().join(name))
                && let Some(pid) = s.strip_suffix('\n')
            {
                // SAFETY: hold only wait access. All subsequent checks use this handle.
                unsafe {
                    let handle = OpenProcess(PROCESS_SYNCHRONIZE, 0, pid.parse().unwrap());
                    assert!(!handle.is_null(), "{name} exited early");
                    return OwnedHandle::from_raw_handle(handle);
                }
            }
            assert!(start.elapsed() < Duration::from_secs(4), "missing {name}");
            thread::sleep(Duration::from_millis(10));
        }
    }
}

#[test]
fn changed_or_missing_provider_image_is_rejected() {
    let _serial = serial();
    let t = Trial::new();
    let image = t.0.path().join("fixture.exe");
    for callback in [false, true] {
        let mut req = request("finish");
        let mut cmd = t.command(&["run"]);
        if callback {
            req["notify"] = json!(true);
            cmd.env("ORCHESTRATOR_CODEX", &image);
        } else {
            req["program"] = json!(image);
        }
        fs::copy(env!("CARGO_BIN_EXE_faults-peer"), &image).unwrap();
        auth::authorize(&mut cmd, &req);
        // Keep a runnable PE image so launching it by mistake is observable.
        fs::OpenOptions::new()
            .append(true)
            .open(&image)
            .unwrap()
            .write_all(b"altered")
            .unwrap();
        rejected_for(
            launch(&mut cmd, &req).wait_with_output().unwrap(),
            "image_changed:",
        );
        fs::remove_file(&image).unwrap();
        rejected_for(
            launch(&mut cmd, &req).wait_with_output().unwrap(),
            if callback {
                "missing_cli:"
            } else {
                "missing_worker:"
            },
        );
        assert_eq!(t.read(&["pending"]), json!([]));
        assert_eq!(t.count("worker"), 0);
    }
}

fn request(prompt: &str) -> Value {
    json!({
        "job":JOB, "program":env!("CARGO_BIN_EXE_faults-peer"), "harness":"opencode",
        "model":"fixture/model", "effort":"max", "prompt":prompt,
        "notify":prompt == "hang", "deadline_ms":now()+30000,
    })
}

#[test]
fn launch_failures_leave_unknown_jobs_without_workers() {
    let _serial = serial();
    let t = Trial::new();
    let db = t.db();
    db.execute_batch(
        "CREATE TRIGGER stop BEFORE INSERT ON jobs BEGIN SELECT RAISE(ABORT,'reservation'); END;",
    )
    .unwrap();
    assert!(!t.run(&request("finish")).status.success());
    assert_eq!(t.read(&["pending"]), json!([]));
    assert_eq!(t.count("worker"), 0);

    // The job exists and CreateProcessW succeeded, but resume must still be gated.
    db.execute_batch(
        "DROP TRIGGER stop;
        CREATE TRIGGER stop BEFORE UPDATE OF state ON jobs WHEN NEW.state='running'
        BEGIN SELECT RAISE(ABORT,'before resume'); END;",
    )
    .unwrap();
    let report = checked(t.run(&request("finish")));
    assert_eq!(report["state"], "unknown");
    assert!(report["settled"].is_null());
    db.execute_batch("DROP TRIGGER stop").unwrap();
    assert!(!t.run(&request("finish")).status.success());
    assert_eq!(t.count("worker"), 0);

    let t = Trial::new();
    let bad = t.0.path().join("invalid.exe");
    fs::write(&bad, b"invalid executable").unwrap();
    let mut req = request("finish");
    req["program"] = json!(bad);
    let report = checked(t.run(&req));
    assert_eq!(report["state"], "unknown");
    assert!(report["settled"].is_null());
    assert!(!t.run(&request("finish")).status.success());
    assert_eq!(t.count("worker"), 0);
}

#[test]
fn failed_commit_is_recovered_as_unknown() {
    let _serial = serial();
    let t = Trial::new();
    let db = t.db();
    // SQLite reports SQLITE_FULL when AUTOINCREMENT runs out of row IDs.
    // Inject that error after updating the outcome, without filling any volume.
    db.execute_batch(
        "CREATE TABLE capped(id INTEGER PRIMARY KEY AUTOINCREMENT);
        INSERT INTO capped VALUES(9223372036854775807);
        CREATE TRIGGER full BEFORE INSERT ON notices WHEN NEW.kind='finished'
        BEGIN INSERT INTO capped VALUES(NULL); END;",
    )
    .unwrap();
    let err = db
        .execute("INSERT INTO capped VALUES(NULL)", [])
        .unwrap_err();
    assert_eq!(err.sqlite_error_code(), Some(ErrorCode::DiskFull));
    let out = t.run(&request("finish"));
    assert!(!out.status.success());
    assert!(out.stdout.is_empty());
    assert!(String::from_utf8_lossy(&out.stderr).contains("full"));
    let before = t.read(&["receive", JOB]);
    assert_eq!(before["state"], "running");
    assert!(before["report"].is_null());
    assert_eq!(before["events"], json!([]));
    db.execute_batch("DROP TRIGGER full").unwrap();
    assert_eq!(t.read(&["recover"])["unknown"], json!([JOB]));
    let after = t.read(&["receive", JOB]);
    assert_eq!(after["state"], "unknown");
    assert!(after["settled"].is_null());
    assert_eq!(after["events"][0]["kind"], "unknown");
    assert!(!t.run(&request("finish")).status.success());
    assert_eq!(t.count("worker"), 1);
}

#[test]
fn corrupt_database_rejects_commands_without_rewriting() {
    let _serial = serial();
    let t = Trial::new();
    assert_eq!(checked(t.run(&request("finish")))["state"], "finished");
    let path = t.0.path().join(DB);
    fs::OpenOptions::new()
        .write(true)
        .open(&path)
        .unwrap()
        .write_all(b"broken header")
        .unwrap();
    let damaged = fs::read(&path).unwrap();
    for args in [&["receive", JOB][..], &["recover"], &["pending"]] {
        let out = t.command(args).output().unwrap();
        assert!(!out.status.success());
        assert!(out.stdout.is_empty());
    }
    assert!(!t.run(&request("finish")).status.success());
    assert_eq!(fs::read(path).unwrap(), damaged);
    assert_eq!(t.count("worker"), 1);
}

#[test]
fn tampered_journal_record_is_rejected() {
    let _serial = serial();
    let t = Trial::new();
    let db = t.db();
    let failed = checked(t.run(&request("unavailable")));
    assert_eq!(failed["state"], "failed");
    db.execute_batch("UPDATE jobs SET state='finished'")
        .unwrap();
    t.expect_rejection(&["receive", JOB]);
    t.expect_rejection(&["pending"]);
    t.expect_rejection(&["claim", JOB, "failed", TOKENS[0]]);
    t.expect_rejection(&["ack", JOB, "failed"]);
    db.execute_batch("UPDATE jobs SET state='failed'").unwrap();
    assert_eq!(t.read(&["receive", JOB]), failed);

    // A forged supervisor loss must not turn a corrupted record into a trusted one.
    db.execute_batch("UPDATE jobs SET state='running', settled=NULL")
        .unwrap();
    let out = t.command(&["recover"]).output().unwrap();
    if out.status.success() {
        let result = checked(out);
        assert_eq!(result["unverified"], json!([JOB]));
        assert_eq!(result["unknown"], json!([]));
    } else {
        rejected(out);
    }
    t.expect_rejection(&["receive", JOB]);
    db.execute(
        "UPDATE jobs SET state='failed', settled=?",
        [failed["settled"].as_i64().unwrap()],
    )
    .unwrap();
    assert_eq!(t.read(&["receive", JOB]), failed);

    // A forged receipt cannot enable deletion. Neither can a substituted owner
    // on an otherwise eligible, genuinely acknowledged job.
    db.execute_batch("UPDATE notices SET ack=created").unwrap();
    t.expect_rejection(&["remove", JOB]);
    t.expect_rejection(&["receive", JOB]);
    db.execute_batch("UPDATE notices SET ack=NULL").unwrap();
    t.succeed(&["ack", JOB, "failed"]);
    let acked = t.read(&["receive", JOB]);
    db.execute("UPDATE jobs SET owner=?", [OTHER]).unwrap();
    for args in [&["receive", JOB][..], &["pending"], &["remove", JOB]] {
        rejected(
            t.command(args)
                .env("CODEX_THREAD_ID", OTHER)
                .output()
                .unwrap(),
        );
    }
    db.execute("UPDATE jobs SET owner=?", [OWNER]).unwrap();
    assert_eq!(t.read(&["receive", JOB]), acked);
    db.execute_batch("UPDATE jobs SET report='forged'").unwrap();
    t.expect_rejection(&["receive", JOB]);
    t.expect_rejection(&["remove", JOB]);
}

#[test]
fn concurrent_readers_agree_and_claims_are_exclusive() {
    let _serial = serial();
    let t = Trial::new();
    let report = checked(t.run(&request("finish")));
    assert_eq!(report["state"], "finished");
    let start = Barrier::new(2);
    thread::scope(|scope| {
        let readers = TOKENS.map(|_| {
            scope.spawn(|| {
                start.wait();
                t.read(&["receive", JOB])
            })
        });
        for reader in readers {
            assert_eq!(reader.join().unwrap(), report);
        }
    });
    t.expect_rejection(&["claim", JOB, "blocked", TOKENS[0]]);
    for token in [
        "",
        "abc",
        "00000000000000000000000000000000",
        "ABCDABCDABCDABCDABCDABCDABCDABCD",
    ] {
        t.expect_rejection(&["claim", JOB, "finished", token]);
        t.expect_rejection(&["ack", JOB, "finished", token]);
    }
    t.expect_rejection(&["claim", JOB, "finished"]);
    t.expect_rejection(&["ack", JOB, "finished", TOKENS[0]]);
    t.expect_rejection(&["ack", JOB, "blocked"]);
    t.expect_rejection(&["remove", JOB]);
    assert_eq!(t.read(&["receive", JOB]), report);

    let before = now();
    let mut attempts = thread::scope(|scope| {
        let readers = TOKENS.map(|token| {
            let mut cmd = t.command(&["claim", JOB, "finished", token]);
            let start = &start;
            scope.spawn(move || {
                start.wait();
                (token, cmd.output().unwrap())
            })
        });
        readers.map(|reader| reader.join().unwrap())
    });
    attempts.sort_by_key(|(_, out)| !out.status.success());
    let [(winner, receipt), (loser, conflict)] = attempts;
    rejected_for(conflict, "event unavailable or already claimed");
    let claimed = checked(receipt);
    let lease = claimed["events"][0]["claim_until"].as_u64().unwrap();
    assert!((before + 30_000..=now() + 30_000).contains(&u128::from(lease)));
    assert_eq!(claimed["report"], "answer");
    assert!(!claimed.to_string().contains(winner));
    t.expect_rejection(&["ack", JOB, "finished"]);
    t.expect_rejection(&["ack", JOB, "finished", loser]);
    rejected(
        t.command(&["ack", JOB, "finished", winner])
            .env("CODEX_THREAD_ID", OTHER)
            .output()
            .unwrap(),
    );
    t.expect_rejection(&["remove", JOB]);
    assert_eq!(t.read(&["receive", JOB]), claimed);
    assert_eq!(t.read(&["pending"])[0]["job"], JOB);

    let ack = ["ack", JOB, "finished", winner];
    t.succeed(&ack);
    let acknowledged = t.read(&["receive", JOB]);
    assert!(acknowledged["events"][0]["ack"].is_i64());
    assert_eq!(acknowledged["report"], "answer");
    t.succeed(&ack);
    t.expect_rejection(&["claim", JOB, "finished", loser]);
    assert_eq!(t.read(&["receive", JOB]), acknowledged);
    assert_eq!(t.read(&["pending"]), json!([]));
}

#[test]
fn removal_rejects_linked_journal_and_keeps_unrelated_files() {
    let _serial = serial();
    let root = tempfile::tempdir().unwrap();
    let t = Trial(tempfile::tempdir_in(root.path()).unwrap());
    let unrelated = t.0.path().join("unrelated");
    fs::write(&unrelated, b"keep").unwrap();
    let req = request("finish");
    assert_eq!(checked(t.run(&req))["state"], "finished");
    t.succeed(&["ack", JOB, "finished"]);
    let original = t.read(&["receive", JOB]);
    rejected(
        t.command(&["remove", JOB])
            .env("CODEX_THREAD_ID", OTHER)
            .output()
            .unwrap(),
    );

    // A junction needs no developer-mode privileges. Both names are local to
    // the private test directory and no user-supplied argument reaches cmd.
    let redirect = root.path().join("redirect");
    let out = Command::new("cmd.exe")
        .current_dir(root.path())
        .args(["/d", "/c", "mklink", "/J", "redirect"])
        .arg(t.0.path().file_name().unwrap())
        .output()
        .unwrap();
    assert!(out.status.success(), "{out:?}");
    assert_eq!(
        fs::canonicalize(&redirect).unwrap(),
        fs::canonicalize(t.0.path()).unwrap()
    );
    rejected_for(
        t.command(&["remove", JOB])
            .env("ORCHESTRATOR_STATE", &redirect)
            .output()
            .unwrap(),
        "unsafe journal path",
    );
    fs::remove_dir(&redirect).unwrap();
    let copy = root.path().join("hardlink");
    let path = t.0.path().join(DB);
    fs::hard_link(&path, &copy).unwrap();
    rejected_for(
        t.command(&["remove", JOB]).output().unwrap(),
        "unsafe journal path",
    );
    fs::remove_file(copy).unwrap();
    assert_eq!(t.read(&["receive", JOB]), original);

    t.succeed(&["remove", JOB]);
    t.succeed(&["remove", JOB]);
    t.expect_rejection(&["receive", JOB]);
    assert_eq!(t.read(&["pending"]), json!([]));
    rejected(t.run(&req));
    assert_eq!(t.count("worker"), 1);
    assert_eq!(fs::read(unrelated).unwrap(), b"keep");
    let db = Connection::open(path).unwrap();
    let minimal: bool = db
        .query_row(
            "SELECT state='removed' AND report IS NULL AND session IS NULL AND reason IS NULL
              AND model IS NULL AND harness IS NULL AND supervisor_pid IS NULL
              AND NOT EXISTS(SELECT 1 FROM notices WHERE job=jobs.job)
         FROM jobs WHERE job=? AND owner=?",
            [JOB, OWNER],
            |row| row.get(0),
        )
        .unwrap();
    assert!(minimal);
}

#[test]
fn unavailable_provider_fails_and_expired_deadline_is_rejected() {
    let _serial = serial();
    let t = Trial::new();
    let mut req = request("unavailable");
    let deadline = now() + 1500;
    req["deadline_ms"] = json!(deadline);
    let failed = checked(t.run(&req));
    assert_eq!(failed["state"], "failed");
    assert_eq!(failed["reason"], "provider unavailable");
    assert_eq!(failed["code"], 0);
    assert!(failed["settled"].is_i64());
    // Model a caller carrying the same absolute deadline to a fresh attempt.
    req["job"] = json!("11111111111111111111111111111111");
    thread::sleep(Duration::from_millis(
        (deadline + 20).saturating_sub(now()) as u64
    ));
    let out = t.run(&req);
    assert!(!out.status.success());
    assert!(String::from_utf8_lossy(&out.stderr).contains("deadline"));
    assert_eq!(t.count("worker"), 1);
}

struct Control(Child);

impl Drop for Control {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

#[test]
fn deadline_under_database_load_stops_worker_tree_and_notifies() {
    let _serial = serial();
    let t = Trial::new();
    let mut control = Control(
        Command::new(env!("CARGO_BIN_EXE_faults-peer"))
            .arg("control")
            .current_dir(t.0.path())
            .spawn()
            .unwrap(),
    );
    let _control = t.observe("control");
    let db = t.db();
    let mut req = request("hang");
    let deadline = now() + 2000;
    req["deadline_ms"] = json!(deadline);
    thread::sleep(Duration::from_millis(300));
    db.execute_batch("BEGIN IMMEDIATE").unwrap();
    let supervisor = t.start(&req);
    thread::sleep(Duration::from_millis(75));
    db.execute_batch("ROLLBACK").unwrap();
    let worker = t.observe("worker");
    let descendant = t.observe("flooded");
    let callback = t.observe("callback");
    let active = t.read(&["receive", JOB]);
    assert_eq!(active["state"], "blocked");
    assert_eq!(active["events"][0]["delivery"], "sending");
    assert_eq!(active["deadline"], json!(deadline));
    assert!(now() < deadline);
    for handle in [&worker, &descendant, &callback] {
        // SAFETY: each process handle remains owned throughout the wait.
        assert_eq!(
            unsafe { WaitForSingleObject(handle.as_raw_handle(), 0) },
            WAIT_TIMEOUT
        );
    }
    for handle in [&worker, &descendant] {
        let wait = (deadline + 2000).saturating_sub(now()) as u32;
        assert_eq!(
            unsafe { WaitForSingleObject(handle.as_raw_handle(), wait) },
            WAIT_OBJECT_0
        );
    }
    let stopped = now();
    assert!(stopped >= deadline);
    assert_eq!(
        unsafe { WaitForSingleObject(callback.as_raw_handle(), 0) },
        WAIT_TIMEOUT
    );
    assert!(control.0.try_wait().unwrap().is_none());
    let result = checked(supervisor.wait_with_output().unwrap());
    assert_eq!(result["state"], "timed-out");
    assert_eq!(result["events"][0]["warning"], "queue_timeout");
    assert_eq!(result["events"][0]["delivery"], "uncertain");
    assert_eq!(result["events"][1]["kind"], "timed-out");
    assert_eq!(result["events"][1]["delivery"], "accepted");
    assert_eq!(
        unsafe { WaitForSingleObject(callback.as_raw_handle(), 0) },
        WAIT_OBJECT_0
    );
    assert!(control.0.try_wait().unwrap().is_none());
    assert_eq!(t.count("callback"), 1);
    assert_eq!(t.count("timeout-notice"), 1);
    println!(
        "Tree exit observed {} ms after deadline while queue still hung",
        stopped - deadline
    );
}
