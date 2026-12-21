//! Scripted provider and queue callback for the admission suite.
#[path = "admission.rs"]
mod common;

use common::{LITERAL, OWNER, wait_for};
use serde_json::{Value, json};
use std::{
    env, fs,
    io::{Read, Write},
    path::Path,
};

fn worker(args: &[String]) {
    // Count actual entries into worker code, independently of launch replies.
    tempfile::Builder::new()
        .prefix("start-")
        .tempfile_in(".")
        .unwrap()
        .keep()
        .unwrap();
    assert!(env::var_os("CODEX_THREAD_ID").is_none());
    assert!(env::var_os("ORCHESTRATOR_AUTH").is_none());
    if args[0] == "--print" {
        assert!(args.windows(2).any(|pair| pair == ["--tools", ""]));
        let mut prompt = String::new();
        std::io::stdin().read_to_string(&mut prompt).unwrap();
        assert_eq!(prompt, LITERAL);
        println!(
            "{}",
            json!({"type":"system","subtype":"init","model":"claude-sonnet-4-6","tools":[],"session_id":"mock"})
        );
        println!(
            "{}",
            json!({"type":"result","subtype":"success","is_error":false,"session_id":"mock","stop_reason":"end_turn","permission_denials":[],"result":prompt})
        );
        return;
    }
    let prompt = args.last().unwrap();
    let config: Value =
        serde_json::from_str(&env::var("OPENCODE_CONFIG_CONTENT").unwrap()).unwrap();
    assert_eq!(config["permission"]["*"], "deny");
    if let Some(label) = prompt.strip_prefix("hold-") {
        assert!(label.bytes().all(|b| b.is_ascii_alphanumeric()));
        // Both mock writers keep the same scratch target open until released.
        let _writer = label.starts_with("writer").then(|| {
            let mut file = fs::OpenOptions::new()
                .create(true)
                .append(true)
                .open("shared")
                .unwrap();
            writeln!(file, "{label}").unwrap();
            file
        });
        fs::write(label, "").unwrap();
        wait_for(|| Path::new("release").exists());
    }
    println!("{}", json!({"type":"step_start","sessionID":"mock"}));
    if prompt == "retry" && args.iter().any(|arg| arg == "fixture/model#max") {
        println!(
            "{}",
            json!({"type":"error","error":{"name":"APIError",
            "data":{"statusCode":503, "isRetryable":true}}})
        );
        std::process::exit(1);
    }
    if prompt == "generic" {
        println!("{}", json!({"type":"error","error":{"name":"APIError"}}));
        std::process::exit(1);
    }
    let text = json!({"argv":args,"cwd":env::current_dir().unwrap()}).to_string();
    println!("{}", json!({"type":"text","part":{"text":text}}));
    println!("{}", json!({"type":"step_finish","part":{"reason":"stop"}}));
}

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("run" | "--print") => worker(&args),
        Some("queue") => {
            assert_eq!(args.len(), 6);
            assert_eq!(args[2], OWNER);
            assert_eq!(args[5], "--resume");
        }
        _ => {}
    }
}
