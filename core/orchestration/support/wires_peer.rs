#[path = "wires.rs"]
mod common;

use common::{Exchange, OWNER, REDIRECT, RESUME, SESSION, SONNET, START, SUMMARY};
use serde_json::{Value, json};
use std::{
    env, fs,
    io::{self, Write},
    path::Path,
    thread,
    time::Duration,
};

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
        json!({"userAgent":"orchestrator/9.9.9 (Windows)"}),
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
            "thread":{"id":SESSION,"cliVersion":"9.9.9","ephemeral":false,"status":{"type":"idle"},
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
    let peers: [(&str, &str, fn(&[String], bool)); 3] = [
        ("codex", "codex.exe", codex),
        ("claude", "claude.exe", claude),
        ("cursor", "agent.exe", cursor),
    ];
    let Some((_, _, peer)) = peers.iter().find(|(_, worker, _)| name == *worker) else {
        return;
    };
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
    peer(&args, Path::new("resume").exists());
    assert_eq!(io::stdin().read_line(&mut String::new()).unwrap(), 0);
}
