//! Black-box signal and delivery checks. The signals-peer binary acts as the
//! provider and queue program inside each temporary workspace.
#[path = "../support/auth.rs"]
mod auth;
#[path = "../support/signals.rs"]
mod common;

use common::{HOSTILE, SECRET, wait_for};
use serde_json::{Value, json};
use std::{
    fs,
    io::Write,
    path::Path,
    process::{Command, Output, Stdio},
    time::{SystemTime, UNIX_EPOCH},
};

const OWNER: &str = "11111111-2222-4333-8444-555555555555";
const JOB: &str = "123456789abcdef0123456789abcdef0";

fn command(dir: &Path) -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_orchestrator"));
    cmd.current_dir(dir)
        .env("PATH", dir)
        .env("CODEX_THREAD_ID", OWNER)
        .env("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")
        .env("ORCHESTRATOR_STATE", dir)
        .env("ORCHESTRATOR_CODEX", env!("CARGO_BIN_EXE_signals-peer"));
    cmd
}

fn checked(output: Output) -> Value {
    assert!(output.status.success(), "{output:?}");
    assert!(output.stderr.is_empty(), "{output:?}");
    assert!(!String::from_utf8_lossy(&output.stdout).contains(SECRET));
    if output.stdout.is_empty() {
        return Value::Null;
    }
    serde_json::from_slice(&output.stdout).unwrap()
}

fn trial(case: &str, state: &str, reason: Option<&str>) -> Value {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fs::write(root.join("case"), case).unwrap();
    let read = |args: &[&str]| checked(command(root).args(args).output().unwrap());
    let mut cmd = command(root);
    let copy = root.join("private-queue.exe");
    if matches!(case, "no-cli" | "changed-cli") {
        fs::copy(env!("CARGO_BIN_EXE_signals-peer"), &copy).unwrap();
        cmd.env("ORCHESTRATOR_CODEX", &copy);
    }
    let budget = if case == "silent" { 1500 } else { 20000 };
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis();
    let request = json!({
        "job":JOB, "harness":"opencode", "program":env!("CARGO_BIN_EXE_signals-peer"),
        "model":"fixture/model", "effort":"max", "prompt":case,
        "deadline_ms":now+budget, "notify":true
    });
    auth::authorize(&mut cmd, &request);
    let mut child = cmd
        .arg("run")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    serde_json::to_writer(child.stdin.take().unwrap(), &request).unwrap();
    if case == "resume" {
        wait_for(&root.join("queued"));
        let live = read(&["receive", JOB]);
        assert_eq!(live["state"], "blocked");
        assert_eq!(live["report"], "BLOCKED: missing input");
        assert_eq!(live["complete"], false);
        assert!(live["settled"].is_null());
        assert!(live["code"].is_null());
        assert_eq!(live["events"][0]["kind"], "blocked");
        fs::write(root.join("continue"), "").unwrap();
    } else if matches!(case, "no-cli" | "changed-cli") {
        // Change the queue image after preflight, before any possible send.
        wait_for(&root.join("started"));
        if case == "no-cli" {
            fs::remove_file(copy).unwrap();
        } else {
            // The same working executable with a changed digest.
            fs::OpenOptions::new()
                .append(true)
                .open(copy)
                .unwrap()
                .write_all(b"changed")
                .unwrap();
        }
        fs::write(root.join("continue"), "").unwrap();
    }
    let result = checked(child.wait_with_output().unwrap());
    assert_eq!(result["state"], state, "{case}: {result}");
    assert_eq!(result["reason"], json!(reason), "{case}");
    assert_eq!(
        result["complete"],
        (matches!(state, "finished" | "blocked") && case != "open-blocker") || case == "nonzero",
        "{case}"
    );
    assert_eq!(
        result["truncated"],
        matches!(case, "line" | "total"),
        "{case}"
    );
    assert!(result["settled"].is_number());
    assert_eq!(result["owner"], OWNER);
    assert_eq!(result["job"], JOB);
    if case != "silent" {
        assert_eq!(result["session"], "fixture");
        assert_eq!(result["code"], if case == "nonzero" { 23 } else { 0 });
    }
    if matches!(case, "line" | "total") {
        assert!(root.join("drained").exists());
        assert_eq!(result["report"], "safe");
        assert!(root.join("prototype.sqlite3").metadata().unwrap().len() < 1 << 20);
    }
    let (delivery, warning) = match case {
        "warning" => ("accepted", Some("resume_failed")),
        "rejected" => ("uncertain", Some("diagnostic")),
        "timeout" => ("uncertain", Some("queue_timeout")),
        "no-cli" | "changed-cli" => ("not-sent", Some("queue_error")),
        _ => ("accepted", None),
    };
    let kinds = if case == "resume" {
        vec!["blocked", state]
    } else {
        vec![state]
    };
    assert_eq!(result["events"].as_array().unwrap().len(), kinds.len());
    assert_eq!(
        read(&["pending"]),
        json!([{"job":JOB,"state":state,"overdue":false}])
    );
    assert_eq!(read(&["receive", JOB]), result);
    let mut expected = Vec::new();
    for (i, kind) in kinds.iter().enumerate() {
        let event = &result["events"][i];
        assert_eq!(event["kind"], *kind);
        assert_eq!(event["delivery"], delivery);
        assert_eq!(event["warning"], json!(warning));
        assert!(event["queue_ms"].is_number());
        assert!(event["ack"].is_null());
        if delivery != "not-sent" {
            let message = format!(
                "Orchestrator job {JOB} {kind}. Retrieve its verified report with scripts/rust-job.ps1 receive -Job {JOB} -Event {kind} and relay it here."
            );
            expected.push(json!([
                "queue",
                "--thread",
                OWNER,
                "--message",
                message,
                "--resume"
            ]));
        }
        if case == "warning" {
            // Simulate two copies reaching the consumer. Check the fixed
            // message before using the trusted job and kind to retrieve each.
            let inbox = fs::read_to_string(root.join("inbox")).unwrap();
            assert_eq!(inbox.lines().count(), 2);
            for message in inbox.lines() {
                assert_eq!(expected[i][4], message);
                assert_eq!(read(&["receive", JOB])["report"], HOSTILE);
                read(&["ack", JOB, kind]);
                assert_eq!(read(&["pending"]), json!([]));
            }
        } else if delivery != "accepted" {
            read(&["ack", JOB, kind]);
            let first = read(&["receive", JOB]);
            assert!(first["events"][i]["ack"].is_number());
            read(&["ack", JOB, kind]);
            assert_eq!(read(&["receive", JOB]), first);
            assert_eq!(read(&["pending"]), json!([]));
        }
    }
    let calls = fs::read_to_string(root.join("calls")).unwrap_or_default();
    let actual: Vec<Value> = calls
        .lines()
        .map(|s| serde_json::from_str(s).unwrap())
        .collect();
    assert_eq!(actual, expected);
    assert_eq!(fs::read(root.join("started")).unwrap(), b"1");
    assert!(!root.join("injected").exists());
    let journal = fs::read(root.join("prototype.sqlite3")).unwrap();
    assert!(
        !journal
            .windows(SECRET.len())
            .any(|b| b == SECRET.as_bytes())
    );
    result
}

fn failed(case: &str, reason: &str) {
    assert_eq!(trial(case, "failed", Some(reason))["report"], "safe");
}

#[test]
fn fragmented_multibyte_text_stream_finishes_with_joined_text() {
    assert_eq!(
        trial("fragmented", "finished", None)["report"],
        "one 🌿 三"
    );
}

#[test]
fn malformed_json_event_fails_with_invalid_json() {
    failed("malformed", "invalid JSON");
}

#[test]
fn truncated_json_event_fails_with_invalid_json() {
    failed("truncated", "invalid JSON");
}

#[test]
fn provider_error_event_fails_with_provider_error() {
    failed("provider", "provider error");
}

#[test]
fn retryable_provider_error_fails_with_provider_unavailable() {
    failed("unavailable", "provider unavailable");
}

#[test]
fn unconfirmed_provider_error_fails_with_provider_error() {
    failed("unconfirmed", "provider error");
}

#[test]
fn user_role_on_text_part_fails_with_unexpected_response_role() {
    failed("wrong-role", "unexpected response role");
}

#[test]
fn tool_role_on_text_part_fails_with_unexpected_response_role() {
    failed("nested-role", "unexpected response role");
}

#[test]
fn tool_type_on_text_part_fails_with_unexpected_text_source() {
    failed("tool-part", "unexpected text source");
}

#[test]
fn text_after_step_finish_fails_with_event_after_completion() {
    failed("post-stop", "event after completion");
}

#[test]
fn tool_use_event_fails_with_unexpected_tool_use() {
    failed("tool", "unexpected tool use");
}

#[test]
fn missing_step_finish_fails_with_incomplete_evidence() {
    failed("missing", "incomplete evidence");
}

#[test]
fn nonzero_exit_fails_with_unsuccessful_exit() {
    failed("nonzero", "unsuccessful exit");
}

#[test]
fn oversized_line_fails_with_output_truncated() {
    failed("line", "output truncated");
}

#[test]
fn oversized_total_output_fails_with_output_truncated() {
    failed("total", "output truncated");
}

#[test]
fn blocked_resume_continues_and_finishes_with_resolved_report() {
    assert_eq!(trial("resume", "finished", None)["report"], "resolved");
}

#[test]
fn blocked_turn_settles_blocked_with_report() {
    assert_eq!(
        trial("blocked", "blocked", None)["report"],
        "BLOCKED: missing input"
    );
}

#[test]
fn silent_worker_times_out_at_deadline() {
    trial("silent", "timed-out", None);
}

#[test]
fn open_blocker_settles_blocked_with_incomplete_evidence() {
    trial("open-blocker", "blocked", Some("incomplete evidence"));
}

#[test]
fn queue_warning_delivers_hostile_report_without_leaking_secrets() {
    assert_eq!(trial("warning", "finished", None)["report"], HOSTILE);
}

#[test]
fn rejected_queue_callback_leaves_uncertain_delivery_and_finishes() {
    assert_eq!(trial("rejected", "finished", None)["report"], "safe");
}

#[test]
fn missing_queue_program_after_preflight_is_not_sent() {
    assert_eq!(trial("no-cli", "finished", None)["report"], "safe");
}

#[test]
fn changed_queue_program_after_preflight_is_not_sent() {
    assert_eq!(trial("changed-cli", "finished", None)["report"], "safe");
}

#[test]
fn queue_callback_timeout_leaves_uncertain_delivery_and_finishes() {
    assert_eq!(trial("timeout", "finished", None)["report"], "safe");
}
