#[path = "flows.rs"]
mod common;

use common::{OWNER, SECRET};
use serde_json::json;
use std::{
    env, fs,
    io::{Read, Write},
    process::Command,
    thread,
    time::Duration,
};

fn fixture(args: &[String]) {
    match args[0].as_str() {
        "--print" => {
            let mut prompt = String::new();
            std::io::stdin().read_to_string(&mut prompt).unwrap();
            assert_eq!(prompt, SECRET);
            assert!(env::var_os("CODEX_APP_TOOLS_PIPE_PATH").is_none());
            if args.contains(&"--mode=ask".to_owned()) {
                assert!(args.contains(&"--disable-auto-update".to_owned()));
                assert!(args.contains(&"json".to_owned()));
            } else {
                assert!(args.windows(2).any(|p| p == ["--tools", ""]));
                assert_eq!(env::var("CLAUDE_CODE_EFFORT_LEVEL").unwrap(), "high");
                println!(
                    "{}",
                    json!({"type":"system","subtype":"init","session_id":"s","model":"claude-sonnet-4-6","tools":[]})
                );
                println!(
                    "{}",
                    json!({"type":"assistant","session_id":"s","message":{"model":"claude-sonnet-4-6","content":[{"type":"text","text":prompt}]}})
                );
            }
            println!(
                "{}",
                json!({"type":"result","session_id":"s","subtype":"success","is_error":false,"result":prompt,"stop_reason":"end_turn","permission_denials":[]})
            );
            return;
        }
        "queue" => {
            assert!(env::var_os("HC_TERMINAL_SOCKET").is_none());
            assert_eq!(args[1], "--thread");
            assert_eq!(args[2], OWNER);
            assert_eq!(args[3], "--message");
            assert_eq!(args[5], "--resume");
            assert!(!args[4].contains(SECRET));
            eprintln!("message was queued, but could not resume thread: {SECRET}");
            writeln!(
                fs::OpenOptions::new()
                    .append(true)
                    .create(true)
                    .open("calls")
                    .unwrap(),
                "{}",
                args[4]
            )
            .unwrap();
            return;
        }
        "descendant" => {
            thread::sleep(Duration::from_millis(1700));
            fs::write("escaped", "!").unwrap();
            return;
        }
        "--no-daemon" => {
            let mut input = String::new();
            std::io::stdin().read_to_string(&mut input).unwrap();
            assert_eq!(input, "stdin sample");
            println!(
                "{}",
                json!({"type":"thread.started","thread_id":"test-thread"})
            );
            println!(
                "{}",
                json!({"type":"item.completed","item":{"type":"agent_message","text":"final"}})
            );
            println!("{}", json!({"type":"turn.completed"}));
            return;
        }
        "run" => {}
        _ => panic!("bad invocation"),
    }
    assert!(env::var_os("CODEX_THREAD_ID").is_none());
    for key in [
        "ORCHESTRATOR_AUTH",
        "NODE_OPTIONS",
        "ANTHROPIC_API_KEY",
        "UNRELATED_CANARY",
        "HC_TERMINAL_SOCKET",
    ] {
        assert!(
            env::var_os(key).is_none(),
            "{key} should not reach OpenCode"
        );
    }
    assert!(args.contains(&"opencode-go/glm-5.4#max".to_string()));
    let prompt = args.last().unwrap();
    if prompt == "flood" {
        println!("{}", "x".repeat(1_100_000));
        return;
    }
    println!("{}", json!({"type":"step_start","sessionID":"fixture"}));
    if prompt == "invalid" {
        println!("not JSON");
        return;
    }
    if prompt == "error" {
        println!("{}", json!({"type":"error"}))
    }
    if prompt == "block" {
        println!("{}", json!({"type":"text","part":{"text":"BLOC"}}));
        println!(
            "{}",
            json!({"type":"text","part":{"text":"KED: private text"}})
        );
        thread::sleep(Duration::from_millis(450));
    } else {
        println!("{}", json!({"type":"text","part":{"text":prompt}}))
    }
    if prompt == "hang" {
        let mut child = Command::new(env::current_exe().unwrap())
            .arg("descendant")
            .spawn()
            .unwrap();
        fs::write("started", "yes").unwrap();
        let _ = child.wait();
    }
    println!("{}", json!({"type":"step_finish","part":{"reason":"stop"}}))
}

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    if !args.is_empty() {
        fixture(&args);
    }
}
