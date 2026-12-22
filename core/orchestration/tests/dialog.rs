//! Black-box OpenCode dialog tests. The authorized worker is the dialog-peer
//! binary, serving a scripted OpenCode API on an ephemeral loopback port.
#[path = "../support/auth.rs"]
mod auth;
#[path = "../support/dialog.rs"]
mod common;

use common::{now, FOLLOW, HISTORY, JOB, NEXT, OWNER, REDIRECT, SESSION, STEER};
use serde::Deserialize;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    env, fs,
    io::Write,
    process::{Command, Output, Stdio},
    sync::{Mutex, MutexGuard},
    thread,
    time::{Duration, Instant},
};

const OTHER: &str = "aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa";
const CLOSE: &str = "44444444444444444444444444444444";
const LATE: &str = "66666666666666666666666666666666";

static SERIAL: Mutex<()> = Mutex::new(());

fn serial() -> MutexGuard<'static, ()> {
    SERIAL.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
}

#[derive(Deserialize)]
struct History {
    dispatches: Vec<String>,
}

struct Lead(tempfile::TempDir);

impl Drop for Lead {
    fn drop(&mut self) {
        if !thread::panicking() {
            return;
        }
        // A failed assertion during streaming must not leave the test worker
        // holding Cargo's executable open until the job deadline.
        for job in [JOB, NEXT] {
            if self
                .command(&["cancel", job])
                .output()
                .is_ok_and(|out| out.status.success())
            {
                let start = Instant::now();
                while start.elapsed() < Duration::from_secs(2) {
                    let report = self
                        .command(&["receive", job])
                        .output()
                        .ok()
                        .and_then(|out| serde_json::from_slice::<Value>(&out.stdout).ok());
                    if report.is_some_and(|v| v["settled"].is_number()) {
                        break;
                    }
                    thread::sleep(Duration::from_millis(35));
                }
            }
        }
    }
}

#[track_caller]
fn checked(out: Output) -> Value {
    assert!(out.status.success(), "{out:?}");
    if out.stdout.is_empty() {
        Value::Null
    } else {
        serde_json::from_slice(&out.stdout).unwrap()
    }
}

fn run(cmd: &mut Command, input: &str) -> Output {
    let mut process = cmd
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    process
        .stdin
        .take()
        .unwrap()
        .write_all(input.as_bytes())
        .unwrap();
    process.wait_with_output().unwrap()
}

impl Lead {
    fn new() -> Self {
        Self(tempfile::tempdir().unwrap())
    }

    fn command(&self, args: &[&str]) -> Command {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_orchestrator"));
        cmd.current_dir(self.0.path())
            .args(args)
            .env("CODEX_THREAD_ID", OWNER)
            .env("ORCHESTRATOR_STATE", self.0.path())
            .env_remove("ORCHESTRATOR_AUTH")
            .env_remove("ORCHESTRATOR_CONTROL");
        cmd
    }

    #[track_caller]
    fn call(&self, args: &[&str]) -> Value {
        checked(self.command(args).output().unwrap())
    }

    fn denied(&self, args: &[&str], owner: &str) {
        let out = self
            .command(args)
            .env("CODEX_THREAD_ID", owner)
            .output()
            .unwrap();
        assert!(!out.status.success(), "{args:?}: {out:?}");
    }

    fn request(&self, job: &str) -> Value {
        let mut req = json!({
            "job":job,"harness":"opencode","model":"opencode-go/glm-5.4","effort":"max",
            "program":env!("CARGO_BIN_EXE_dialog-peer"),"deadline_ms":now()+20_000,
            "interactive":true, "notify":true, "prompt": "start",
        });
        if job != JOB {
            req["continue_from"] = json!(JOB);
            req["prompt"] = json!("continue");
        }
        req
    }

    fn submit(&self, req: &Value, thread: &str) -> Output {
        let mut cmd = self.command(&["submit"]);
        cmd.env("CODEX_THREAD_ID", thread);
        if req["notify"] == true {
            cmd.env("ORCHESTRATOR_CODEX", env!("CARGO_BIN_EXE_dialog-peer"))
                .env("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop");
        }
        auth::authorize(&mut cmd, req);
        run(&mut cmd, &req.to_string())
    }

    fn control(&self, job: &str, kind: &str, id: &str, text: &str) -> Command {
        let mut cmd = self.command(&[kind, job, id]);
        let auth = json!({
            "thread":OWNER,"job":job,"kind":kind,"id":id,
            "text_sha256":format!("{:x}",Sha256::digest(text.as_bytes())),
            "workspace":self.0.path()
        });
        cmd.env("ORCHESTRATOR_CONTROL", auth.to_string());
        cmd
    }

    fn send(&self, job: &str, kind: &str, id: &str, text: &str) -> Output {
        run(&mut self.control(job, kind, id, text), text)
    }

    fn wait(&self, op: &str, job: &str, ready: impl Fn(&Value) -> bool) -> Value {
        let start = Instant::now();
        loop {
            let v = self.call(&[op, job]);
            if ready(&v) {
                return v;
            }
            assert!(
                start.elapsed() < Duration::from_secs(8),
                "waiting for {op}: {v}, report: {}",
                self.call(&["receive", job])
            );
            thread::sleep(Duration::from_millis(35));
        }
    }

    fn until(&self, job: &str, index: usize, status: &str) -> Value {
        self.wait("dialog", job, |v| v["commands"][index]["status"] == status)
    }

    fn settled(&self, job: &str, state: &str) -> Value {
        let report = self.wait("receive", job, |v| {
            !v["settled"].is_null()
                && v["events"]
                    .as_array()
                    .is_some_and(|events| events.iter().all(|e| e["delivery"] == "accepted"))
        });
        assert_eq!(report["state"], state, "{report}");
        report
    }

    fn start(&self) {
        assert_eq!(checked(self.submit(&self.request(JOB), OWNER))["job"], JOB);
        let d = self.until(JOB, 0, "streaming");
        assert_eq!(d["session"], SESSION);
        assert_eq!(d["commands"][0]["id"], JOB);
        assert!(d["commands"][0]["reply"].is_null());
    }

    fn dispatches(&self) -> Vec<String> {
        serde_json::from_slice::<History>(&fs::read(self.0.path().join(HISTORY)).unwrap())
            .unwrap()
            .dispatches
    }

    fn cleanup(&self, job: &str) {
        self.call(&["ack", job, "finished"]);
        self.denied(&["remove", job], OWNER);
        let dialog = self.call(&["dialog", job]);
        for item in dialog["commands"].as_array().unwrap() {
            assert!(item["ack"].is_null());
            self.call(&["dialog-ack", job, item["id"].as_str().unwrap()]);
        }
        self.call(&["dialog-ack", job, job]);
        assert!(
            self.call(&["dialog", job])["commands"]
                .as_array()
                .unwrap()
                .iter()
                .all(|item| item["ack"].is_number())
        );
        self.call(&["remove", job]);
        self.denied(&["dialog", job], OWNER);
    }
}

#[test]
fn steer_follow_close_continuation_approval_and_acknowledgment() {
    let _serial = serial();
    let lead = Lead::new();
    let req = lead.request(JOB);
    let mut unauthorized = req.clone();
    unauthorized["interactive"] = json!(false);
    let mut cmd = lead.command(&["submit"]);
    auth::authorize(&mut cmd, &unauthorized);
    assert!(!run(&mut cmd, &req.to_string()).status.success());
    lead.start();
    lead.denied(&["watch", JOB], OTHER);
    lead.wait("dialog", JOB, |v| {
        v["commands"][0]["preview"] == "partial original"
    });
    let watch = lead
        .command(&["watch", JOB])
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    lead.denied(&["dialog", JOB], OTHER);
    lead.denied(&["dialog-ack", JOB, JOB], OWNER);
    let mut mismatch = lead.control(JOB, "steer", STEER, "different");
    assert!(!run(&mut mismatch, REDIRECT).status.success());
    let mut missing = lead.command(&["steer", JOB, STEER]);
    assert!(!run(&mut missing, REDIRECT).status.success());
    let other = Lead::new();
    let mut wrong_workspace = other.control(JOB, "steer", STEER, REDIRECT);
    wrong_workspace.env("ORCHESTRATOR_STATE", lead.0.path());
    assert!(!run(&mut wrong_workspace, REDIRECT).status.success());
    for _ in 0..2 {
        assert_eq!(
            checked(lead.send(JOB, "steer", STEER, REDIRECT))["id"],
            STEER
        );
    }
    assert!(!lead.send(JOB, "steer", STEER, "conflict").status.success());
    let d = lead.until(JOB, 1, "streaming");
    assert_eq!(d["commands"][0]["status"], "interrupted");
    assert!(d["commands"][0]["reply"].is_null());
    checked(lead.send(JOB, "follow", FOLLOW, "then summarize"));
    let d = lead.until(JOB, 2, "accepted");
    assert_eq!(d["commands"][1]["status"], "streaming");
    assert_eq!(
        checked(lead.send(JOB, "follow", FOLLOW, "then summarize"))["status"],
        "accepted"
    );
    checked(lead.send(JOB, "close", CLOSE, ""));
    assert!(!lead.send(JOB, "follow", LATE, "too late").status.success());
    fs::write(lead.0.path().join("release"), "").unwrap();
    assert_eq!(lead.settled(JOB, "finished")["session"], SESSION);
    let watched = watch.wait_with_output().unwrap();
    assert!(watched.status.success());
    let states = String::from_utf8(watched.stdout).unwrap();
    assert!(states.contains("partial original"));
    assert!(states.lines().last().unwrap().contains("finished"));
    let d = lead.call(&["dialog", JOB]);
    assert_eq!(d["commands"].as_array().unwrap().len(), 4);
    for (index, id, reply) in [
        (1, STEER, "redirected"),
        (2, FOLLOW, "summary"),
        (3, CLOSE, "closed"),
    ] {
        let cmd = &d["commands"][index];
        assert_eq!(cmd["id"], id);
        assert_eq!(cmd["status"], "answered");
        assert_eq!(cmd["reply"], reply);
    }
    lead.denied(&["dialog-ack", JOB, STEER], OTHER);
    assert!(!lead.submit(&lead.request(LATE), OTHER).status.success());
    assert_eq!(lead.dispatches(), [JOB, STEER, "interrupt", FOLLOW]);

    checked(lead.submit(&lead.request(NEXT), OWNER));
    let d = lead.until(NEXT, 0, "answered");
    assert_eq!(d["session"], SESSION);
    assert_eq!(d["commands"][0]["reply"], "continued");
    // A steer arriving after completion may never become another prompt.
    checked(lead.send(NEXT, "steer", LATE, "stale"));
    lead.until(NEXT, 1, "failed");
    checked(lead.send(NEXT, "close", CLOSE, ""));
    lead.settled(NEXT, "finished");
    assert_eq!(lead.dispatches(), [JOB, STEER, "interrupt", FOLLOW, NEXT]);
    lead.cleanup(NEXT);
    lead.cleanup(JOB);
    assert_eq!(lead.call(&["pending"]), json!([]));
}

#[test]
fn interrupt_unacknowledged_leaves_turn_uncertain() {
    let _serial = serial();
    let lead = Lead::new();
    fs::write(lead.0.path().join("miss"), "").unwrap();
    lead.start();
    checked(lead.send(JOB, "steer", STEER, REDIRECT));
    let report = lead.wait("receive", JOB, |v| v["state"] == "unknown");
    assert!(report["settled"].is_null());
    let d = lead.call(&["dialog", JOB]);
    assert_eq!(d["commands"][1]["status"], "uncertain");
    assert_eq!(lead.dispatches(), [JOB, STEER, "interrupt"]);
}

#[test]
fn cancelled_job_settles_before_deadline() {
    let _serial = serial();
    let lead = Lead::new();
    lead.start();
    lead.call(&["cancel", JOB]);
    let report = lead.settled(JOB, "cancelled");
    assert!(report["settled"].as_i64().unwrap() < report["deadline"].as_i64().unwrap());
    assert_eq!(
        lead.call(&["dialog", JOB])["commands"][0]["status"],
        "uncertain"
    );
    assert_eq!(lead.dispatches(), [JOB]);
}

#[test]
fn stalled_provider_times_out_at_deadline() {
    let _serial = serial();
    let lead = Lead::new();
    fs::write(lead.0.path().join("stall"), "").unwrap();
    let mut req = lead.request(JOB);
    let deadline = now() + 3000;
    req["deadline_ms"] = json!(deadline);
    checked(lead.submit(&req, OWNER));
    let report = lead.settled(JOB, "timed-out");
    assert!(lead.0.path().join("stalled").exists());
    assert!(report["settled"].as_u64().unwrap() < deadline + 1500);
    assert_eq!(lead.dispatches(), [JOB]);
}

#[test]
fn blocked_report_then_resolved_follow_up_notifies() {
    let _serial = serial();
    let lead = Lead::new();
    fs::write(lead.0.path().join("block"), "").unwrap();
    let mut req = lead.request(JOB);
    req["notify"] = json!(true);
    checked(lead.submit(&req, OWNER));
    let report = lead.wait("receive", JOB, |v| {
        v["state"] == "blocked" && v["events"][0]["delivery"] == "accepted"
    });
    assert!(report["settled"].is_null());
    assert_eq!(report["report"], "BLOCKED: need input");
    checked(lead.send(JOB, "follow", FOLLOW, "then summarize"));
    lead.until(JOB, 1, "answered");
    checked(lead.send(JOB, "close", CLOSE, ""));
    let result = lead.wait("receive", JOB, |v| v["events"][1]["delivery"] == "accepted");
    assert_eq!(result["state"], "finished");
    assert_eq!(result["report"], "resolved");
    assert_eq!(result["events"].as_array().unwrap().len(), 2);
    assert_eq!(
        fs::read_to_string(lead.0.path().join("notified")).unwrap(),
        "blocked\nfinished\n"
    );
    lead.call(&["ack", JOB, "blocked"]);
    lead.cleanup(JOB);
}
