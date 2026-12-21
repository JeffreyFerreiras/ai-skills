//! Each temporary workspace gets a copy of this executable as its only worker.
//! Script the CLI peers over real stdio pipes and drive the public dialog CLI.
#[path = "../support/auth.rs"]
mod auth;

use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    env, fs,
    io::{self, Write},
    path::Path,
    process::{Command, Output, Stdio},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const OWNER: &str = "11111111-2222-4333-8444-555555555555";
const SESSION: &str = "ffffffff-1111-4222-8333-444444444444";
const JOB: &str = "11111111111111111111111111111111";
const STEER: &str = "22222222222222222222222222222222";
const FOLLOW: &str = "33333333333333333333333333333333";
const CLOSE: &str = "44444444444444444444444444444444";
const NEXT: &str = "55555555555555555555555555555555";
const SONNET: &str = "claude-sonnet-4-6";

type Exchange = (&'static str, &'static str);
const START: Exchange = ("start", "partial original");
const REDIRECT: Exchange = ("change direction\n新しい方針 🐈", "redirected");
const SUMMARY: Exchange = ("then summarize", "summary");
const RESUME: Exchange = ("continue", "continued");

fn read() -> Value {
    let mut line = String::new();
    assert_ne!(io::stdin().read_line(&mut line).unwrap(), 0, "early EOF");
    serde_json::from_str(&line).unwrap()
}

fn emit(v: Value) {
    println!("{v}");
    io::stdout().flush().unwrap();
}

fn request(method: &str) -> Value {
    let v = read();
    assert_eq!(v["method"], method, "{v}");
    v
}

// The driver releases the second response only after submitting follow and
// close. This makes all observations independent of token and process speeds.
fn hold_redirect(prompt: &str) {
    if prompt == REDIRECT.0 {
        while !Path::new("release").exists() {
            thread::sleep(Duration::from_millis(15));
        }
    }
}

fn turns(resume: bool) -> &'static [Exchange] {
    if resume {
        &[RESUME]
    } else {
        &[START, REDIRECT, SUMMARY]
    }
}

fn codex(args: &[String], resume: bool) {
    assert_eq!(args[..3], ["--no-daemon", "app-server", "--stdio"]);
    let reply = |r: &Value, result: Value| emit(json!({"id":r["id"],"result":result}));
    reply(
        &request("initialize"),
        json!({"userAgent":"orchestrator/0.174.0 (Windows)"}),
    );
    request("initialized");
    reply(
        &request("config/read"),
        json!({"config":{"model_provider":"openai","mcp_servers":{}}}),
    );
    let open = request(if resume {
        "thread/resume"
    } else {
        "thread/start"
    });
    let p = &open["params"];
    if resume {
        assert_eq!(p["threadId"], SESSION);
    }
    assert_eq!(p["model"], "gpt-5");
    assert_eq!(p["config"]["model_reasoning_effort"], "high");
    assert_eq!(p["sandbox"], "read-only");
    assert_eq!(p["approvalPolicy"], "never");
    reply(
        &open,
        json!({
            "thread":{"id":SESSION,"cliVersion":"0.174.0","ephemeral":false,"status":{"type":"idle"},
              "cwd":p["cwd"],"model":"gpt-5","reasoningEffort":"high","modelProvider":"openai","turns":[]},
            "cwd":p["cwd"],"model":"gpt-5","modelProvider":"openai","reasoningEffort":"high",
            "approvalPolicy":"never","approvalsReviewer":"user","sandbox":{"type":"readOnly","networkAccess":false}
        }),
    );
    let mut turn = String::new();
    for &(prompt, answer) in turns(resume) {
        let steer = prompt == REDIRECT.0;
        let r = request(if steer { "turn/steer" } else { "turn/start" });
        let p = &r["params"];
        assert_eq!(p["threadId"], SESSION);
        assert_eq!(p["input"][0]["text"], prompt);
        if steer {
            assert_eq!(p["expectedTurnId"], turn);
            reply(&r, json!({"turnId":turn}));
        } else {
            turn = format!("aaaaaaaa-bbbb-4ccc-8ddd-{:012}", prompt.len());
            reply(
                &r,
                json!({"turn":{"id":turn,"status":"inProgress","error":null}}),
            );
        }
        let notify = |method: &str, mut params: Value| {
            params["threadId"] = json!(SESSION);
            params["turnId"] = json!(turn);
            emit(json!({"method":method,"params":params}));
        };
        let id = format!("msg_{}", prompt.len());
        notify(
            "item/completed",
            json!({"item":{"type":"userMessage","id":format!("user_{id}"),
            "clientId":p["clientUserMessageId"],"content":p["input"]}}),
        );
        let mut item = json!({"id":id,"type":"agentMessage","phase":"final_answer","text":""});
        notify("item/started", json!({"item":item}));
        notify(
            "item/agentMessage/delta",
            json!({"itemId":id,"delta":answer}),
        );
        if prompt == START.0 {
            continue;
        }
        hold_redirect(prompt);
        item["text"] = json!(answer);
        notify("item/completed", json!({"item":item}));
        notify(
            "turn/completed",
            json!({"turn":{"id":turn,"status":"completed","items":[item],"error":null}}),
        );
    }
}

fn cursor(args: &[String], resume: bool) {
    assert!(args.iter().any(|s| s == "--mode=ask"));
    assert!(args.windows(2).any(|w| w == ["--model", "gpt-5"]));
    assert_eq!(args.last().unwrap(), "acp");
    let reply = |r: &Value, result: Value| {
        assert_eq!(r["jsonrpc"], "2.0");
        emit(json!({"jsonrpc":"2.0","id":r["id"],"result":result}));
    };
    let chunk = |kind: &str, text: &str| {
        emit(json!({"jsonrpc":"2.0","method":"session/update",
        "params":{"sessionId":SESSION,"update":{"sessionUpdate":kind,"content":{"type":"text","text":text}}}}))
    };
    reply(
        &request("initialize"),
        json!({"protocolVersion":1,"agentCapabilities":{"loadSession":true}}),
    );
    let open = request(if resume {
        "session/load"
    } else {
        "session/new"
    });
    let options = json!([{"id":"mode","currentValue":"ask"},{"id":"model","currentValue":"gpt-5"}]);
    let mut result = json!({"modes":{"currentModeId":"ask"},"models":{"currentModelId":"gpt-5"},"configOptions":options});
    if resume {
        assert_eq!(open["params"]["sessionId"], SESSION);
        chunk("user_message_chunk", SUMMARY.0);
        chunk("agent_message_chunk", SUMMARY.1);
    } else {
        result["sessionId"] = json!(SESSION);
    }
    reply(&open, result);
    for (key, value) in [("mode", "ask"), ("model", "gpt-5")] {
        let r = request("session/set_config_option");
        assert_eq!(r["params"]["configId"], key);
        assert_eq!(r["params"]["value"], value);
        reply(&r, json!({"configOptions":options}));
    }
    for &(prompt, answer) in turns(resume) {
        let r = request("session/prompt");
        assert_eq!(r["params"]["sessionId"], SESSION);
        assert_eq!(r["params"]["prompt"][0]["text"], prompt);
        chunk("agent_message_chunk", answer);
        if prompt == START.0 {
            let cancel = request("session/cancel");
            assert!(cancel["id"].is_null());
            assert_eq!(cancel["params"]["sessionId"], SESSION);
            reply(&r, json!({"stopReason":"cancelled"}));
        } else {
            hold_redirect(prompt);
            reply(&r, json!({"stopReason":"end_turn"}));
        }
    }
}

fn claude(args: &[String], resume: bool) {
    assert!(args.windows(2).any(|w| w == ["--tools", ""]));
    assert!(
        args.windows(2)
            .any(|w| w == ["--permission-mode", "dontAsk"])
    );
    assert!(args.windows(2).any(|w| w == ["--model", SONNET]));
    assert_eq!(env::var("CLAUDE_CODE_EFFORT_LEVEL").unwrap(), "high");
    let flag = if resume { "--resume" } else { "--session-id" };
    let session = &args.windows(2).find(|w| w[0] == flag).unwrap()[1];
    let control = |kind: &str, response: Value| {
        let r = read();
        assert_eq!(r["type"], "control_request");
        assert_eq!(r["request"]["subtype"], kind);
        emit(
            json!({"type":"control_response","response":{"request_id":r["request_id"],"subtype":"success","response":response}}),
        );
    };
    control("initialize", json!({}));
    for &(prompt, answer) in turns(resume) {
        let mut user = read();
        assert_eq!(user["type"], "user");
        assert_eq!(user["session_id"], session.as_str());
        assert_eq!(user["message"], json!({"role":"user","content":prompt}));
        user["isReplay"] = json!(true);
        let uuid = &user["uuid"];
        let message = format!("msg_{}", prompt.len());
        let event = |mut v: Value| {
            v["session_id"] = json!(session);
            emit(v);
        };
        let lifecycle = |state: &str| {
            event(json!({"type":"command_lifecycle","command_uuid":uuid,"state":state}))
        };
        let stream = |body: Value| {
            event(json!({"type":"stream_event","api_message_id":message,
            "user_message_uuid":uuid,"user_message_uuids":[uuid],"event":body}))
        };
        lifecycle("queued");
        lifecycle("started");
        event(
            json!({"type":"system","subtype":"init","cwd":env::current_dir().unwrap(),"tools":[],
            "mcp_servers":[],"model":SONNET,"permissionMode":"dontAsk","claude_code_version":"2.1.353",
            "user_message_uuids":[uuid]}),
        );
        event(user.clone());
        stream(
            json!({"type":"message_start","message":{"role":"assistant","model":SONNET,"id":message}}),
        );
        stream(
            json!({"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}),
        );
        stream(
            json!({"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":answer}}),
        );
        if prompt == START.0 {
            control("interrupt", json!({"still_queued":[]}));
            event(
                json!({"type":"result","user_message_uuid":uuid,"user_message_uuids":[uuid],
                "subtype":"error_during_execution","terminal_reason":"aborted_streaming",
                "is_error":true,"stop_reason":null,"permission_denials":[]}),
            );
            lifecycle("cancelled");
        } else {
            hold_redirect(prompt);
            event(
                json!({"type":"assistant","user_message_uuid":uuid,"user_message_uuids":[uuid],
                "message":{"role":"assistant","id":message,"model":SONNET,"content":[{"type":"text","text":answer}]}}),
            );
            event(
                json!({"type":"result","user_message_uuid":uuid,"user_message_uuids":[uuid],
                "subtype":"success","terminal_reason":"completed","is_error":false,
                "stop_reason":"end_turn","permission_denials":[],"result":answer}),
            );
            lifecycle("completed");
        }
    }
}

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
        cmd.env("ORCHESTRATOR_CODEX", env::current_exe().unwrap())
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
            env::current_exe().unwrap(),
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

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    if args.first().map(String::as_str) == Some("queue") {
        assert_eq!(args.len(), 6);
        assert_eq!(args[2], OWNER);
        assert_eq!(args[5], "--resume");
        return;
    }
    let exe = env::current_exe().unwrap();
    let name = exe.file_name().unwrap().to_str().unwrap();
    let peers = [
        ("codex", "codex.exe", codex as fn(&[String], bool)),
        ("claude", "claude.exe", claude),
        ("cursor", "agent.exe", cursor),
    ];
    if let Some((_, _, peer)) = peers.iter().find(|(_, worker, _)| name == *worker) {
        std::panic::set_hook(Box::new(|info| {
            let _ = fs::write("worker-error", info.to_string());
        }));
        for key in [
            "CODEX_THREAD_ID",
            "ORCHESTRATOR_AUTH",
            "ORCHESTRATOR_CONTROL",
        ] {
            assert!(env::var_os(key).is_none());
        }
        let args = env::args().skip(1).collect::<Vec<_>>();
        peer(&args, Path::new("resume").exists());
        assert_eq!(io::stdin().read_line(&mut String::new()).unwrap(), 0);
        return;
    }
    for (harness, worker, _) in peers {
        Lead {
            workspace: tempfile::tempdir().unwrap(),
            harness,
            worker,
        }
        .conversation();
        println!(
            "PASS synthetic {harness} streaming, steering, queued follow-up, continuation and acknowledgment"
        );
    }
}
