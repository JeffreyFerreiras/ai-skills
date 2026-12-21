#[path = "dialog.rs"]
mod common;

use common::{now, FOLLOW, HISTORY, JOB, NEXT, OWNER, REDIRECT, SESSION, STEER};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    env, fs,
    io::{BufRead, BufReader, Read, Write},
    net::TcpListener,
    path::Path,
    process, thread,
    time::Duration,
};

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
        queue();
    } else if env::args().nth(1).as_deref() == Some("serve") {
        serve();
    }
}
