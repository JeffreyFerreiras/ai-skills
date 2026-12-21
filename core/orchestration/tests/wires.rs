//! Drive the public dialog CLI against scripted CLI peers over real stdio pipes.
//! A copy of the wires-peer binary impersonates each provider in a temporary workspace.
#[path = "../support/auth.rs"]
mod auth;
#[path = "../support/wires.rs"]
mod common;

use common::{OWNER, REDIRECT, RESUME, SONNET, START, SUMMARY};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    env, fs,
    io::Write,
    process::{Command, Output, Stdio},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const JOB: &str = "11111111111111111111111111111111";
const STEER: &str = "22222222222222222222222222222222";
const FOLLOW: &str = "33333333333333333333333333333333";
const CLOSE: &str = "44444444444444444444444444444444";
const NEXT: &str = "55555555555555555555555555555555";

struct Lead {
    workspace: tempfile::TempDir,
    harness: &'static str,
    worker: &'static str,
}

impl Lead {
    fn command(&self, args: &[&str]) -> Command {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_orchestrator"));
        cmd.current_dir(self.workspace.path())
            .args(args)
            .env("CODEX_THREAD_ID", OWNER)
            .env("ORCHESTRATOR_STATE", self.workspace.path())
            .env_remove("ORCHESTRATOR_AUTH")
            .env_remove("ORCHESTRATOR_CONTROL")
            .env_remove("ANTHROPIC_API_KEY")
            .env_remove("CLAUDE_CODE_OAUTH_TOKEN")
            .env_remove("CURSOR_API_KEY")
            .env_remove("CODEX_HOME");
        cmd
    }

    #[track_caller]
    fn checked(&self, out: Output) -> Value {
        if let Ok(why) = fs::read_to_string(self.workspace.path().join("worker-error")) {
            panic!("{} worker: {why}", self.harness);
        }
        assert!(out.status.success(), "{}: {out:?}", self.harness);
        if out.stdout.is_empty() {
            Value::Null
        } else {
            serde_json::from_slice(&out.stdout).unwrap()
        }
    }

    fn send(&self, mut cmd: Command, text: &str) -> Value {
        let mut child = cmd
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        child
            .stdin
            .take()
            .unwrap()
            .write_all(text.as_bytes())
            .unwrap();
        self.checked(child.wait_with_output().unwrap())
    }

    #[track_caller]
    fn call(&self, args: &[&str]) -> Value {
        self.checked(self.command(args).output().unwrap())
    }

    fn submit(&self, job: &str) {
        let (model, effort) = match self.harness {
            "claude" => (SONNET, "high"),
            "cursor" => ("gpt-5", "default"),
            "codex" => ("gpt-5", "high"),
            _ => unreachable!(),
        };
        let deadline = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_millis()
            + 20_000;
        let mut body = json!({"job":job,"harness":self.harness,"model":model,"effort":effort,
            "program":self.workspace.path().join(self.worker),"deadline_ms":deadline,
            "interactive":true,"notify":true,"prompt":START.0});
        if job == NEXT {
            body["continue_from"] = json!(JOB);
            body["prompt"] = json!(RESUME.0);
        }
        let mut cmd = self.command(&["submit"]);
        cmd.env("ORCHESTRATOR_CODEX", env!("CARGO_BIN_EXE_wires-peer"))
            .env("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop");
        auth::authorize(&mut cmd, &body);
        assert_eq!(self.send(cmd, &body.to_string())["job"], job);
    }

    fn control(&self, job: &str, kind: &str, id: &str, text: &str) {
        let mut cmd = self.command(&[kind, job, id]);
        let grant = json!({"thread":OWNER,"job":job,"kind":kind,"id":id,
            "text_sha256":format!("{:x}",Sha256::digest(text.as_bytes())),
            "workspace":self.workspace.path()});
        cmd.env("ORCHESTRATOR_CONTROL", grant.to_string());
        assert_eq!(self.send(cmd, text)["id"], id);
    }

    fn wait(&self, op: &str, job: &str, ready: impl Fn(&Value) -> bool) -> Value {
        let start = Instant::now();
        loop {
            let value = self.call(&[op, job]);
            if ready(&value) {
                return value;
            }
            assert!(
                start.elapsed() < Duration::from_secs(8) && value["state"] != "unknown",
                "{} {op}: {value}, report: {}",
                self.harness,
                self.call(&["receive", job])
            );
            thread::sleep(Duration::from_millis(30));
        }
    }

    fn finished(&self, job: &str, session: &Value, reply: &str) {
        let report = self.wait("receive", job, |v| {
            v["settled"].is_number()
                && v["events"]
                    .as_array()
                    .is_some_and(|events| events.iter().all(|e| e["delivery"] == "accepted"))
        });
        assert_eq!(report["state"], "finished", "{report}");
        assert_eq!(&report["session"], session);
        assert_eq!(report["report"], reply);
    }

    fn acknowledge(&self, job: &str, ids: &[&str]) {
        self.call(&["ack", job, "finished"]);
        assert!(
            !self
                .command(&["remove", job])
                .output()
                .unwrap()
                .status
                .success()
        );
        for id in ids {
            self.call(&["dialog-ack", job, id]);
        }
        let d = self.call(&["dialog", job]);
        assert!(
            d["commands"]
                .as_array()
                .unwrap()
                .iter()
                .all(|row| row["ack"].is_number())
        );
        self.call(&["remove", job]);
    }

    fn conversation(&self) {
        fs::copy(
            env!("CARGO_BIN_EXE_wires-peer"),
            self.workspace.path().join(self.worker),
        )
        .unwrap();
        self.submit(JOB);
        let d = self.wait("dialog", JOB, |v| v["commands"][0]["preview"] == START.1);
        let session = &d["session"];
        assert!(session.is_string());
        assert_eq!(d["commands"][0]["status"], "streaming");
        assert!(d["commands"][0]["reply"].is_null());
        self.control(JOB, "steer", STEER, REDIRECT.0);
        self.wait("dialog", JOB, |v| v["commands"][1]["preview"] == REDIRECT.1);
        self.control(JOB, "follow", FOLLOW, SUMMARY.0);
        self.control(JOB, "close", CLOSE, "");
        let d = self.call(&["dialog", JOB]);
        let rows = &d["commands"];
        assert_eq!(rows[0]["status"], "interrupted");
        assert!(rows[0]["reply"].is_null() && rows[0]["preview"].is_null());
        assert_eq!(rows[1]["status"], "streaming");
        assert_eq!(rows[2]["status"], "queued");
        assert_eq!(rows[3]["status"], "queued");
        fs::write(self.workspace.path().join("release"), "").unwrap();
        self.finished(JOB, session, SUMMARY.1);
        let d = self.call(&["dialog", JOB]);
        for (i, id, reply) in [
            (1, STEER, REDIRECT.1),
            (2, FOLLOW, SUMMARY.1),
            (3, CLOSE, "closed"),
        ] {
            let row = &d["commands"][i];
            assert_eq!(row["id"], id);
            assert_eq!(row["status"], "answered");
            assert_eq!(row["reply"], reply);
            assert!(row["ack"].is_null());
        }

        fs::write(self.workspace.path().join("resume"), "").unwrap();
        self.submit(NEXT);
        let d = self.wait("dialog", NEXT, |v| v["commands"][0]["status"] == "answered");
        assert_eq!(&d["session"], session);
        assert_eq!(d["commands"][0]["reply"], RESUME.1);
        // A correction for a completed turn must never become a new prompt.
        self.control(NEXT, "steer", STEER, "too late");
        self.wait("dialog", NEXT, |v| v["commands"][1]["status"] == "failed");
        self.control(NEXT, "close", CLOSE, "");
        self.finished(NEXT, session, RESUME.1);
        self.acknowledge(NEXT, &[NEXT, STEER, CLOSE]);
        self.acknowledge(JOB, &[JOB, STEER, FOLLOW, CLOSE]);
        assert_eq!(self.call(&["pending"]), json!([]));
    }
}

impl Drop for Lead {
    fn drop(&mut self) {
        if thread::panicking() {
            for job in [JOB, NEXT] {
                let _ = self.command(&["cancel", job]).output();
            }
        }
    }
}

fn conversation(harness: &'static str, worker: &'static str) {
    Lead {
        workspace: tempfile::tempdir().unwrap(),
        harness,
        worker,
    }
    .conversation();
}

#[test]
fn codex_streaming_steering_follow_up_continuation_and_acknowledgment() {
    conversation("codex", "codex.exe");
}

#[test]
fn claude_streaming_steering_follow_up_continuation_and_acknowledgment() {
    conversation("claude", "claude.exe");
}

#[test]
fn cursor_streaming_steering_follow_up_continuation_and_acknowledgment() {
    conversation("cursor", "agent.exe");
}
