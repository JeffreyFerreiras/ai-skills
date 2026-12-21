//! Drive the supervisor CLI against the flows-peer fixture binary, which
//! impersonates the OpenCode worker, Codex notifier and harness CLIs.
#[path = "../support/auth.rs"]
mod auth;
#[path = "../support/flows.rs"]
mod common;

use common::{OWNER, SECRET};
use serde_json::{Value, json};
use std::{
    fs,
    io::Write,
    path::{Path, PathBuf},
    process::{Command, Output, Stdio},
    sync::OnceLock,
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const JOB: &str = "11111111111111111111111111111111";
const PEER: &str = env!("CARGO_BIN_EXE_flows-peer");
const DESKTOP: &[(&str, &str)] = &[("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")];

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

fn request(program: &Path, job: &str, prompt: &str) -> Value {
    json!({"job":job,"harness":"opencode","program":program,"model":"opencode-go/glm-5.4","effort":"max","prompt":prompt,"deadline_ms":now()+20_000,"notify":true})
}

struct Portable {
    _dir: tempfile::TempDir,
    exe: PathBuf,
}

/// Every scenario launches one relocated executable under a portable path.
/// Copying it into each workspace made parallel tests serialize on the
/// platform image scan, so the copy is shared and workspaces stay separate.
fn orchestrator() -> &'static Path {
    static PORTABLE: OnceLock<Portable> = OnceLock::new();
    &PORTABLE
        .get_or_init(|| {
            let dir = tempfile::Builder::new()
                .prefix("portable 測試 ")
                .tempdir()
                .unwrap();
            let exe = dir.path().join("orchestrator.exe");
            fs::copy(env!("CARGO_BIN_EXE_orchestrator"), &exe).unwrap();
            Portable { _dir: dir, exe }
        })
        .exe
}

fn invoke(
    folder: &Path,
    args: &[&str],
    data: Option<Value>,
    owner: &str,
    context: &[(&str, &str)],
) -> Output {
    let mut cmd = Command::new(orchestrator());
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
        .env("ORCHESTRATOR_CODEX", PEER)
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

#[track_caller]
fn checked(out: Output) -> Value {
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(&out.stdout).unwrap()
}

struct Lead(tempfile::TempDir);

impl Lead {
    fn new() -> Self {
        let dir = tempfile::Builder::new()
            .prefix("portable 測試 ")
            .tempdir()
            .unwrap();
        let lead = Self(dir);
        // The first launch of the relocated executable pays the platform
        // image scan; keep that outside scenarios with tight deadlines.
        assert!(lead.call(&["pending"], None).status.success());
        lead
    }

    fn path(&self) -> &Path {
        self.0.path()
    }

    fn make(&self, num: u8, prompt: &str) -> Value {
        request(Path::new(PEER), &format!("{num:032x}"), prompt)
    }

    fn call(&self, args: &[&str], data: Option<Value>) -> Output {
        invoke(self.path(), args, data, OWNER, DESKTOP)
    }

    fn run(&self, r: Value) -> Value {
        checked(self.call(&["run"], Some(r)))
    }
}

#[test]
fn unlaunchable_preview_harness_is_rejected() {
    let lead = Lead::new();
    let mut preview = lead.make(9, "no launch");
    preview["harness"] = json!("cursor");
    assert!(!lead.call(&["run"], Some(preview)).status.success());
}

#[test]
fn expired_deadline_is_rejected() {
    let lead = Lead::new();
    let mut expired = lead.make(10, "expired");
    expired["deadline_ms"] = json!(now() - 1);
    assert!(!lead.call(&["run"], Some(expired)).status.success());
}

#[test]
fn missing_program_reports_missing_worker() {
    let lead = Lead::new();
    let missing = request(&lead.path().join("missing.exe"), JOB, "no launch");
    let out = lead.call(&["run"], Some(missing));
    assert!(!out.status.success());
    assert!(
        String::from_utf8_lossy(&out.stderr).starts_with("missing_worker:"),
        "{out:?}"
    );
}

#[test]
fn pending_is_empty_before_any_submission() {
    let lead = Lead::new();
    assert_eq!(checked(lead.call(&["pending"], None)), json!([]));
}

#[test]
fn accepted_job_round_trips_prompt_and_guards_duplicate_and_foreign_receive() {
    let lead = Lead::new();
    let arg = "path with spaces \"; & %! Ω \\";
    let r = lead.run(lead.make(1, arg));
    assert_eq!(r["report"], arg);
    assert_eq!(r["state"], "finished");
    assert_eq!(r["events"][0]["delivery"], "accepted");
    assert_eq!(r["events"][0]["warning"], "resume_failed");
    assert!(r["events"][0]["queue_ms"].is_i64());
    assert!(!r.to_string().contains(SECRET));
    assert!(
        !lead
            .call(&["run"], Some(lead.make(1, "different")))
            .status
            .success()
    );
    assert!(
        !invoke(
            lead.path(),
            &["receive", r["job"].as_str().unwrap()],
            None,
            "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            DESKTOP
        )
        .status
        .success()
    );
}

/// A finished job and a blocked job each queue exactly one notice, so the
/// blocked job's cumulative call count proves the blocked event is not
/// notified twice when it also settles.
#[test]
fn blocked_job_notifies_once_and_dedups_acknowledgment() {
    let lead = Lead::new();
    let r = lead.run(lead.make(1, "accepted"));
    let block = lead.run(lead.make(2, "block"));
    assert_eq!(block["state"], "blocked");
    assert_eq!(block["events"].as_array().unwrap().len(), 1);
    assert!(block["events"][0]["created"].as_i64().unwrap() < block["settled"].as_i64().unwrap());
    assert_eq!(
        fs::read_to_string(lead.path().join("calls"))
            .unwrap()
            .lines()
            .count(),
        2
    );
    let blocked = block["job"].as_str().unwrap();
    assert_eq!(checked(lead.call(&["receive", blocked], None)), block);
    for i in 0..2 {
        assert!(
            lead.call(&["ack", blocked, "blocked"], None)
                .status
                .success(),
            "{i}"
        )
    }
    assert!(lead.call(&["remove", blocked], None).status.success());
    assert!(!lead.call(&["receive", blocked], None).status.success());
    assert_eq!(
        checked(lead.call(&["receive", r["job"].as_str().unwrap()], None)),
        r
    );
}

#[test]
fn partial_terminal_context_is_denied() {
    let lead = Lead::new();
    let herdr = [
        ("HC_TERMINAL_ID", "t17"),
        ("HC_TERMINAL_SOCKET", r"\\.\pipe\herdr-test"),
        ("HC_SCOPE", "test-scope"),
    ];
    let denied = invoke(
        lead.path(),
        &["run"],
        Some(lead.make(13, "partial context")),
        OWNER,
        &herdr[..2],
    );
    assert!(!denied.status.success());
    assert!(
        String::from_utf8_lossy(&denied.stderr)
            .contains("expected Codex Desktop or a local Herdr terminal")
    );
}

#[test]
fn herdr_terminal_context_reports_owner_and_finished_result() {
    let lead = Lead::new();
    let herdr = [
        ("HC_TERMINAL_ID", "t17"),
        ("HC_TERMINAL_SOCKET", r"\\.\pipe\herdr-test"),
        ("HC_SCOPE", "test-scope"),
    ];
    let report = checked(invoke(
        lead.path(),
        &["run"],
        Some(lead.make(13, "herdr report")),
        OWNER,
        &herdr,
    ));
    assert_eq!(report["owner"], OWNER);
    assert_eq!(report["report"], "herdr report");
    assert_eq!(report["state"], "finished");
    assert_eq!(report["events"][0]["delivery"], "accepted");
}

#[test]
fn codex_harness_reads_prompt_from_stdin() {
    let lead = Lead::new();
    let mut c = lead.make(3, "stdin sample");
    c["harness"] = json!("codex");
    c["model"] = json!("demo");
    c["effort"] = json!("high");
    assert_eq!(lead.run(c)["state"], "finished");
}

#[test]
fn claude_harness_streams_prompt_through_peer() {
    let lead = Lead::new();
    let mut claude = lead.make(11, SECRET);
    claude["harness"] = json!("claude");
    claude["model"] = json!("claude-sonnet-4-6");
    claude["effort"] = json!("high");
    assert_eq!(lead.run(claude)["state"], "finished");
}

#[test]
fn cursor_harness_runs_the_renamed_peer() {
    let lead = Lead::new();
    let agent = lead.path().join("cursor-agent.exe");
    fs::copy(PEER, &agent).unwrap();
    let mut cursor = lead.make(12, SECRET);
    cursor["program"] = json!(agent);
    cursor["harness"] = json!("cursor");
    cursor["model"] = json!("sonnet-4-thinking");
    cursor["effort"] = json!("default");
    assert_eq!(lead.run(cursor)["state"], "finished");
}

#[test]
fn invalid_output_fails_job() {
    let lead = Lead::new();
    assert_eq!(lead.run(lead.make(4, "invalid"))["state"], "failed")
}

#[test]
fn provider_error_fails_job() {
    let lead = Lead::new();
    assert_eq!(lead.run(lead.make(5, "error"))["state"], "failed")
}

#[test]
fn oversized_output_fails_job() {
    let lead = Lead::new();
    assert_eq!(lead.run(lead.make(6, "flood"))["state"], "failed")
}

#[test]
fn deadline_interrupts_a_hung_worker() {
    let lead = Lead::new();
    let mut late = lead.make(7, "hang");
    late["deadline_ms"] = json!(now() + 650);
    assert_eq!(lead.run(late)["state"], "timed-out");
    assert!(lead.path().join("started").exists());
}

#[test]
fn cancel_terminates_the_worker_process_tree() {
    let lead = Lead::new();
    checked(lead.call(&["submit"], Some(request(Path::new(PEER), JOB, "hang"))));
    wait_for(|| lead.path().join("started").exists());
    let cancel = lead.call(&["cancel", JOB], None);
    assert!(
        cancel.status.success(),
        "{:?}, {:?}",
        cancel,
        checked(lead.call(&["receive", JOB], None))
    );
    wait_for(|| checked(lead.call(&["receive", JOB], None))["state"] == "cancelled");
    thread::sleep(Duration::from_millis(1900));
    assert!(!lead.path().join("escaped").exists());
}
