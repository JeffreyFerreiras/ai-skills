//! Black-box dialog tests. The authorized worker is this executable, serving a
//! scripted OpenCode API on an ephemeral loopback port. No provider is involved.
#[path = "../support/auth.rs"]
mod auth;

use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    env, fs,
    io::{BufRead, BufReader, Read, Write},
    net::TcpListener,
    path::Path,
    process::{self, Command, Output, Stdio},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const OWNER: &str = "11111111-2222-4333-8444-555555555555";
const OTHER: &str = "aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa";
const JOB: &str = "11111111111111111111111111111111";
const STEER: &str = "22222222222222222222222222222222";
const FOLLOW: &str = "33333333333333333333333333333333";
const CLOSE: &str = "44444444444444444444444444444444";
const NEXT: &str = "55555555555555555555555555555555";
const LATE: &str = "66666666666666666666666666666666";
const SESSION: &str = "ses_fixture";
const REDIRECT: &str = "Change direction\n新しい方針 🐈";
const HISTORY: &str = "worker.json";

fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis() as u64
}

fn authorization() -> String {
    use windows_sys::Win32::Security::Cryptography::{
        CRYPT_STRING_BASE64, CRYPT_STRING_NOCRLF, CryptBinaryToStringA,
    };
    let password = env::var("OPENCODE_SERVER_PASSWORD").unwrap();
    assert_eq!(password.len(), 64);
    assert!(password.bytes().all(|b| b.is_ascii_hexdigit()));
    assert_eq!(env::var("OPENCODE_SERVER_USERNAME").unwrap(), "opencode");
    let credentials = format!("opencode:{password}");
    let mut bytes = [0; 128];
    let mut len = bytes.len() as u32;
    // SAFETY: both buffers span their stated lengths for this call.
    unsafe {
        assert_ne!(
            CryptBinaryToStringA(
                credentials.as_ptr(),
                credentials.len() as u32,
                CRYPT_STRING_BASE64 | CRYPT_STRING_NOCRLF,
                bytes.as_mut_ptr(),
                &mut len,
            ),
            0
        );
    }
    format!(
        "Basic {}",
        std::str::from_utf8(&bytes[..len as usize]).unwrap()
    )
}

#[derive(Default, Deserialize, Serialize)]
struct Session {
    info: Value,
    messages: Vec<Value>,
    inbox: Vec<Value>,
    dispatches: Vec<String>,
}

impl Session {
    fn load(path: &Path) -> Self {
        serde_json::from_slice(&fs::read(path).unwrap()).unwrap()
    }

    fn create(&mut self, mut info: Value) {
        assert!(self.info.is_null(), "continuation created another session");
        assert_eq!(info["agent"], "build");
        assert_eq!(
            info["model"],
            json!({"providerID":"opencode-go","id":"glm-5.4","variant":"max"})
        );
        assert_eq!(
            info["permissions"],
            json!([{"action":"*","resource":"*","effect":"deny"}])
        );
        info["id"] = json!(SESSION);
        info["projectID"] = json!("global");
        info["location"] = json!({"directory":env::current_dir().unwrap()});
        info["cost"] = json!(0);
        info["tokens"] = json!({"input":0,"output":0,"reasoning":0,"cache":{"read":0,"write":0}});
        info["time"] = json!({"created":now(),"updated":now(),"idle":now()});
        self.info = info;
    }

    fn start(&mut self, item: &Value, text: &str) {
        self.info["time"]["busy"] = json!(now() + 1);
        self.messages.push(json!({
            "id":item["id"],"type":"user","time":{"created":now()},"text":item["payload"]["text"]
        }));
        self.messages.push(json!({
            "id":format!("msg_assistant{}",self.messages.len()),"type":"assistant",
            "agent":"build","model":self.info["model"],"time":{"created":now()},
            "content":[{"type":"text","text":text}]
        }));
    }

    fn finish(&mut self) {
        let answer = self.messages.last_mut().unwrap();
        answer["finish"] = json!("stop");
        answer["time"]["completed"] = json!(now());
        self.info["time"].as_object_mut().unwrap().remove("busy");
        self.info["time"]["idle"] = json!(now());
    }

    fn prompt(&mut self, body: Value) -> Value {
        let text = body["text"].as_str().unwrap();
        let (id, delivery) = match text {
            "start" => (JOB, "queue"),
            REDIRECT => (STEER, "steer"),
            "then summarize" => (FOLLOW, "queue"),
            "continue" => (NEXT, "queue"),
            other => panic!("unexpected prompt {other:?}"),
        };
        assert_eq!(body["id"], format!("msg_{id}"));
        assert_eq!(body["delivery"], delivery);
        assert_eq!(body["resume"], delivery == "queue");
        self.dispatches.push(id.to_owned());
        let item = json!({"id":body["id"],"type":"user","payload":{"text":text},
            "delivery":delivery,"sessionID":SESSION,"time":{"created":now()}});
        match id {
            JOB if Path::new("block").exists() => {
                self.start(&item, "BLOCKED: need input");
                self.finish()
            }
            FOLLOW if Path::new("block").exists() => {
                self.start(&item, "resolved");
                self.finish()
            }
            JOB => self.start(&item, "partial original"),
            STEER | FOLLOW => self.inbox.push(item.clone()),
            NEXT => {
                assert_eq!(self.messages.len(), 6);
                self.start(&item, "continued");
                self.finish();
            }
            _ => unreachable!(),
        }
        json!({"data":item})
    }

    fn api(&mut self, method: &str, path: &str, body: Value) -> Value {
        let (route, query) = path.split_once('?').unwrap_or((path, ""));
        // Keep the redirected response open until the parent requests close.
        // Releasing the worker then completes both turns in provider order.
        let release = self.inbox.first().is_some_and(|i| i["delivery"] == "queue")
            && Path::new("release").exists();
        if release {
            self.finish();
            let item = self.inbox.pop().unwrap();
            self.start(&item, "summary");
            self.finish();
        }
        let response = match (method, route) {
            ("POST", "/api/session") => {
                self.create(body);
                json!({"data":self.info})
            }
            ("GET", "/api/session/ses_fixture") => json!({"data":self.info}),
            ("GET", "/api/session/ses_fixture/inbox") => json!({"data":self.inbox}),
            ("GET", "/api/session/ses_fixture/message") => {
                assert!(query.split('&').any(|s| s == "order=asc"));
                if !self.messages.is_empty() && Path::new("stall").exists() {
                    fs::write("stalled", "").unwrap();
                    thread::sleep(Duration::from_secs(15));
                }
                json!({"data":self.messages,"cursor":{"next":null,"previous":null}})
            }
            ("POST", "/api/session/ses_fixture/prompt") => self.prompt(body),
            ("POST", "/api/session/ses_fixture/interrupt") => {
                assert!(query.split('&').any(|s| s == "resume=true"));
                self.dispatches.push("interrupt".into());
                assert_eq!(self.inbox.len(), 1);
                let interrupted = !Path::new("miss").exists();
                if interrupted {
                    let item = self.inbox.pop().unwrap();
                    self.start(&item, "redirected");
                }
                json!({"interrupted":interrupted})
            }
            _ => panic!("unexpected {method} {path}"),
        };
        if method == "POST" || release {
            fs::write(HISTORY, serde_json::to_vec(self).unwrap()).unwrap();
        }
        response
    }
}

fn serve() {
    assert_eq!(
        env::args().skip(1).collect::<Vec<_>>(),
        ["serve", "--stdio", "--hostname", "127.0.0.1", "--port", "0"]
    );
    for key in [
        "ORCHESTRATOR_AUTH",
        "ORCHESTRATOR_CONTROL",
        "CODEX_THREAD_ID",
    ] {
        assert!(env::var_os(key).is_none());
    }
    let config: Value =
        serde_json::from_str(&env::var("OPENCODE_CONFIG_CONTENT").unwrap()).unwrap();
    assert_eq!(config["permission"]["*"], "deny");
    let auth = authorization();
    let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
    let url = format!("http://{}", listener.local_addr().unwrap());
    let mut session = if Path::new(HISTORY).exists() {
        Session::load(Path::new(HISTORY))
    } else {
        Session::default()
    };
    println!("{}", json!({"url":url}));
    std::io::stdout().flush().unwrap();
    let mut challenged = false;
    let mut verified = false;
    for socket in listener.incoming() {
        let mut socket = socket.unwrap();
        socket
            .set_read_timeout(Some(Duration::from_secs(2)))
            .unwrap();
        let mut reader = BufReader::new(&socket);
        let mut line = String::new();
        reader.read_line(&mut line).unwrap();
        let mut words = line.split_ascii_whitespace();
        let method = words.next().unwrap();
        let path = words.next().unwrap();
        let mut authorized = false;
        let mut len = 0;
        for header in (&mut reader).lines() {
            let header = header.unwrap();
            if header.is_empty() {
                break;
            }
            let (key, value) = header.split_once(':').unwrap();
            if key.eq_ignore_ascii_case("authorization") {
                authorized = value.trim() == auth;
            }
            if key.eq_ignore_ascii_case("content-length") {
                len = value.trim().parse().unwrap();
            }
        }
        assert!(len <= 1 << 20);
        let mut bytes = vec![0; len];
        reader.read_exact(&mut bytes).unwrap();
        let (status, body) = if !authorized {
            challenged = method == "GET" && path == "/api/info";
            ("401 Unauthorized", json!({}))
        } else if method == "GET" && path == "/api/info" {
            assert!(challenged);
            verified = true;
            (
                "200 OK",
                json!({"version":"2.4.5","pid":process::id(),"urls":[url]}),
            )
        } else {
            assert!(verified);
            let request = if bytes.is_empty() {
                Value::Null
            } else {
                serde_json::from_slice(&bytes).unwrap()
            };
            ("200 OK", session.api(method, path, request))
        };
        let payload = body.to_string();
        write!(socket, "HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{payload}", payload.len()).unwrap();
    }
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
            "program":env::current_exe().unwrap(),"deadline_ms":now()+20_000,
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
            cmd.env("ORCHESTRATOR_CODEX", env::current_exe().unwrap())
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
        Session::load(&self.0.path().join(HISTORY)).dispatches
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

fn conversation() {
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

fn interrupted_false() {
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

fn cancellation() {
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

fn stalled_deadline() {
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

fn notify() {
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

fn queue() {
    let args = env::args().skip(1).collect::<Vec<_>>();
    assert_eq!(args.len(), 6);
    assert_eq!(args[2], OWNER);
    assert_eq!(args[5], "--resume");
    let words: Vec<_> = args[4].split_whitespace().collect();
    let job = words[2];
    let kind = words[3].trim_end_matches('.');
    assert_eq!(
        args[4],
        format!(
            "Orchestrator job {job} {kind}. Retrieve its verified report with scripts/rust-job.ps1 receive -Job {job} -Event {kind} and relay it here."
        )
    );
    let mut output = fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open("notified")
        .unwrap();
    writeln!(output, "{kind}").unwrap();
}

fn main() {
    if env::args().nth(1).as_deref() == Some("queue") {
        return queue();
    }
    if env::args().nth(1).as_deref() == Some("serve") {
        return serve();
    }
    conversation();
    notify();
    interrupted_false();
    cancellation();
    stalled_deadline();
    println!(
        "PASS synthetic OpenCode dialog, steer, queue, continuation, approval, ack, cancellation and stalled deadline"
    );
}
