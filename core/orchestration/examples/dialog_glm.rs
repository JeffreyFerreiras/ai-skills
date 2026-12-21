//! Opt-in live test. Makes included OpenCode Go calls only with --live.
//! Use only with verified billing, worker hash and a private empty test folder.
#[path = "../support/auth.rs"]
mod auth;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    env, fs,
    io::Write,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis() as u64
}
fn id() -> String {
    format!(
        "{:032x}",
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    )
}
fn hash(s: &str) -> String {
    format!("{:x}", Sha256::digest(s.as_bytes()))
}
struct Probe {
    engine: PathBuf,
    cli: PathBuf,
    dir: PathBuf,
    owner: String,
    job: String,
    started: Instant,
}
impl Probe {
    fn execute(&self, args: &[&str], body: Option<Value>, input: Option<&str>) -> Value {
        let mut c = Command::new(&self.engine);
        c.current_dir(&self.dir)
            .args(args)
            .env("ORCHESTRATOR_STATE", self.dir.join("state"))
            .env("ORCHESTRATOR_CODEX", env::current_exe().unwrap())
            .env("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")
            .env("CODEX_THREAD_ID", &self.owner)
            .env_remove("ORCHESTRATOR_AUTH")
            .env_remove("ORCHESTRATOR_CONTROL")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        let mut raw = String::new();
        if let Some(body) = body {
            auth::authorize(&mut c, &body);
            raw = body.to_string();
        }
        if let Some(text) = input {
            raw = text.to_owned();
            c.env(
                "ORCHESTRATOR_CONTROL",
                json!({"workspace":self.dir,"thread":self.owner,"job":self.job,
                "kind":args[0],"id":args[2],"text_sha256":hash(text)})
                .to_string(),
            );
        }
        let mut child = c.spawn().unwrap();
        if !raw.is_empty() {
            child
                .stdin
                .take()
                .unwrap()
                .write_all(raw.as_bytes())
                .unwrap()
        }
        let out = child.wait_with_output().unwrap();
        assert!(
            out.status.success(),
            "{}: {}",
            args[0],
            String::from_utf8_lossy(&out.stderr)
        );
        if out.stdout.is_empty() {
            Value::Null
        } else {
            serde_json::from_slice(&out.stdout).unwrap()
        }
    }
    fn read(&self, op: &str) -> Value {
        self.execute(&[op, &self.job], None, None)
    }
    fn submit(&self, prompt: &str, prior: Option<&str>) {
        let body = json!({"harness":"opencode","job":self.job,"program":self.cli,"prompt":prompt,
            "model":"opencode-go/glm-5.4","effort":"max","notify":true,"interactive":true,
            "continue_from":prior,"concurrency":1,"deadline_ms":now()+145000});
        let receipt = self.execute(&["submit"], Some(body), None);
        assert_eq!(receipt["job"], self.job);
        assert_eq!(receipt["thread"], self.owner);
    }
    fn send(&self, kind: &str, text: &str) -> String {
        let next = id();
        let receipt = self.execute(&[kind, &self.job, &next], None, Some(text));
        assert_eq!(receipt["id"], next);
        assert_eq!(receipt["kind"], kind);
        assert_eq!(receipt["status"], "queued");
        next
    }
    fn event(&self, stage: &str, detail: Value) {
        println!(
            "{}",
            json!({"stage":stage,"elapsed_ms":self.started.elapsed().as_millis(),"evidence":detail})
        )
    }
    fn wait(&self, index: usize, target: &str) -> Value {
        let start = Instant::now();
        let mut prev = String::new();
        loop {
            let view = self.read("dialog");
            let cmd = &view["commands"][index];
            let status = cmd["status"].as_str().unwrap_or("");
            if prev != status {
                self.event(
                    "state",
                    json!({"index":index,"kind":cmd["kind"],"status":status}),
                );
                prev = status.into()
            }
            if status == target
                || (target == "preview"
                    && status == "streaming"
                    && cmd["preview"]
                        .as_str()
                        .is_some_and(|s| !s.trim().is_empty()))
            {
                return view;
            }
            if matches!(status, "failed" | "uncertain" | "answered" | "interrupted")
                || start.elapsed() > Duration::from_secs(110)
            {
                let report = self.read("receive");
                panic!(
                    "wanted {target}, got {status}, job {}, reason {}",
                    report["state"], report["reason"]
                );
            }
            thread::sleep(Duration::from_millis(70));
        }
    }
    fn finish(&self, expected: &str) -> String {
        let close = self.send("close", "");
        let start = Instant::now();
        loop {
            let report = self.read("receive");
            if report["settled"].is_number()
                && report["events"]
                    .as_array()
                    .is_some_and(|events| events.iter().all(|e| e["delivery"] == "accepted"))
            {
                assert_eq!(report["state"], "finished");
                assert_eq!(report["report"].as_str().unwrap().trim(), expected);
                assert_eq!(report["complete"], true);
                for event in report["events"].as_array().unwrap() {
                    self.execute(
                        &["ack", &self.job, event["kind"].as_str().unwrap()],
                        None,
                        None,
                    );
                }
                break;
            }
            assert!(start.elapsed() < Duration::from_secs(15));
            thread::sleep(Duration::from_millis(50))
        }
        let view = self.read("dialog");
        let commands = view["commands"].as_array().unwrap();
        assert_eq!(commands.last().unwrap()["id"], close);
        for c in commands {
            let key = c["id"].as_str().unwrap();
            self.execute(&["dialog-ack", &self.job, key], None, None);
        }
        let acked = self.read("dialog");
        self.execute(&["dialog-ack", &self.job, &close], None, None);
        assert_eq!(acked, self.read("dialog"));
        assert!(
            acked["commands"]
                .as_array()
                .unwrap()
                .iter()
                .all(|c| c["ack"].is_number())
        );
        assert_eq!(self.read("pending"), json!([]));
        self.event(
            "closed",
            json!({"verified":true,"acknowledgments":commands.len(),"pending":0}),
        );
        view["session"].as_str().unwrap().to_owned()
    }
    fn exercise(&mut self, busy: bool) {
        let token = format!("CEDAR-{}", 1000 + now() % 9000);
        self.submit(&format!("No tools or files. For this session remember the project codename {token} and an inventory of 307 marbles. Now write a 1500-word short story about a lighthouse. Begin with the story."),None);
        let initial = self.wait(0, "preview");
        self.event("active", json!({"first_message_streaming":true,"visible_text_bytes":initial["commands"][0]["preview"].as_str().unwrap().len()}));
        let correction = "Stop the story immediately. We need to pack the remembered inventory into bags. Capacity is missing. Reply with exactly BLOCKED: followed by a space, the project codename from my first message, and then the words needs capacity. No other text.";
        let steer = self.send("steer", correction);
        let instruction = "Bags hold 16 marbles each. Use the inventory from my first message. Compute the minimum number of whole bags. Output only BAGS- followed by the integer.";
        let queued = busy.then(|| {
            self.wait(1, "delivered");
            let key = self.send("follow", instruction);
            let status = self.wait(2, "accepted");
            assert!(matches!(
                status["commands"][1]["status"].as_str(),
                Some("delivered" | "streaming")
            ));
            self.event(
                "busy_queue",
                json!({"accepted_before_previous_answer":true}),
            );
            key
        });
        let answer = self.wait(1, "answered");
        assert_eq!(answer["session"], initial["session"]);
        assert_eq!(answer["commands"][0]["status"], "interrupted");
        assert_eq!(answer["commands"][1]["id"], steer);
        let reply = answer["commands"][1]["reply"].as_str().unwrap().trim();
        assert_eq!(reply, format!("BLOCKED: {token} needs capacity"));
        self.event(
            "steered",
            json!({"matched_nonce":true,"original_interrupted":true}),
        );
        let follow = queued.unwrap_or_else(|| self.send("follow", instruction));
        let dup = self.execute(&["follow", &self.job, &follow], None, Some(instruction));
        assert_eq!(dup["id"], follow);
        let reply = self.wait(2, "answered");
        assert_eq!(reply["commands"].as_array().unwrap().len(), 3);
        assert_eq!(
            reply["commands"][2]["reply"].as_str().unwrap().trim(),
            "BAGS-20"
        );
        self.event(
            "follow",
            json!({"answer":"BAGS-20","duplicate_suppressed":true}),
        );
        let sid = self.finish("BAGS-20");
        let prior = std::mem::replace(&mut self.job, id());
        self.submit("Use the original project codename and original marble count from earlier in this session. Return exactly the codename, then a slash, then the count. No other text.",Some(&prior));
        let resumed = self.wait(0, "answered");
        assert_eq!(resumed["session"], sid);
        let expected = format!("{token}/307");
        assert_eq!(self.finish(&expected), sid);
        self.event("continuation",json!({"new_supervisor":true,"same_provider_session":true,"recalled_nonce_and_count":true}));
        for job in [&prior, &self.job] {
            self.execute(&["remove", job], None, None);
        }
        let state = self.dir.join("state");
        let journal = rusqlite::Connection::open_with_flags(
            state.join("prototype.sqlite3"),
            rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY,
        )
        .unwrap();
        for table in ["dialog_images", "commands"] {
            assert_eq!(
                journal
                    .query_row(&format!("SELECT COUNT(*) FROM {table}"), [], |r| r
                        .get::<_, i64>(0))
                    .unwrap(),
                0
            );
        }
        assert!(
            fs::read_dir(state)
                .unwrap()
                .all(|f| f.unwrap().file_name() == "prototype.sqlite3")
        );
        self.event(
            "cleanup",
            json!({"saved_images":0,"command_rows":0,"temporary_directories":0}),
        );
    }
}

fn main() {
    let args: Vec<_> = env::args().collect();
    if args.get(1).is_some_and(|a| a == "queue") {
        assert_eq!(args.len(), 7);
        assert_eq!(args[2], "--thread");
        assert_eq!(args[4], "--message");
        assert_eq!(args[6], "--resume");
        return;
    }
    assert!(
        args.len() == 5 && matches!(args[1].as_str(), "--live" | "--live-queue"),
        "dialog_glm --live|--live-queue ABSOLUTE_OPENCODE_EXE TRUSTED_SHA256 NEW_TEST_DIR"
    );
    let cli = Path::new(&args[2]);
    assert!(cli.is_absolute());
    let mut hash = Sha256::new();
    std::io::copy(&mut fs::File::open(cli).unwrap(), &mut hash).unwrap();
    assert_eq!(format!("{:x}", hash.finalize()), args[3].to_lowercase());
    fs::create_dir(&args[4]).unwrap();
    let uid = id();
    let mut probe = Probe {
        engine: env::current_exe()
            .unwrap()
            .parent()
            .unwrap()
            .parent()
            .unwrap()
            .join("orchestrator.exe"),
        cli: cli.into(),
        owner: format!(
            "{}-{}-{}-{}-{}",
            &uid[..8],
            &uid[8..12],
            &uid[12..16],
            &uid[16..20],
            &uid[20..]
        ),
        dir: fs::canonicalize(&args[4]).unwrap(),
        job: id(),
        started: Instant::now(),
    };
    if let Err(err) = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        probe.exercise(args[1] == "--live-queue")
    })) {
        let _ = Command::new(&probe.engine)
            .current_dir(&probe.dir)
            .env("ORCHESTRATOR_STATE", probe.dir.join("state"))
            .env("CODEX_THREAD_ID", &probe.owner)
            .args(["cancel", &probe.job])
            .output();
        std::panic::resume_unwind(err)
    }
}
