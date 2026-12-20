//! Synthetic host approvals for fixtures only. Never derive production approvals from stdin.
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{env, fs, path::Path, process::Command};

fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn image_digest(path: &Path) -> String {
    match fs::File::open(path) {
        Ok(mut file) => {
            let mut hash = Sha256::new();
            std::io::copy(&mut file, &mut hash).unwrap();
            format!("{:x}", hash.finalize())
        }
        // Let the engine diagnose missing executables in preflight tests.
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => "0".repeat(64),
        Err(e) => panic!("cannot read fixture {}: {e}", path.display()),
    }
}

pub fn authorize(cmd: &mut Command, body: &Value) {
    let program = Path::new(body["program"].as_str().unwrap());
    let hashes = hashes(program, body["prompt"].as_str().unwrap());
    authorize_with_hashes(cmd, body, &hashes);
}

// Benchmarks hash their fixtures before starting the launch timer.
pub struct Hashes {
    program: String,
    prompt: String,
}

pub fn hashes(program: &Path, prompt: &str) -> Hashes {
    Hashes {
        program: image_digest(program),
        prompt: digest(prompt.as_bytes()),
    }
}

pub fn authorize_with_hashes(cmd: &mut Command, body: &Value, hashes: &Hashes) {
    let setting = |name: &str| {
        cmd.get_envs()
            .find(|(key, _)| *key == name)
            .map(|(_, value)| value.map(ToOwned::to_owned))
            .unwrap_or_else(|| env::var_os(name))
    };
    let owner = setting("CODEX_THREAD_ID").unwrap();
    let workspace = std::path::absolute(cmd.get_current_dir().unwrap_or(Path::new("."))).unwrap();
    let cli = (body["notify"] == true).then(|| {
        let Some(cli) = setting("ORCHESTRATOR_CODEX") else {
            return "0".repeat(64);
        };
        if cli == body["program"].as_str().unwrap() {
            hashes.program.clone()
        } else {
            image_digest(Path::new(&cli))
        }
    });
    let included = body["model"]
        .as_str()
        .is_some_and(|m| m.starts_with("opencode-go/"));
    let policy = json!({
        "protocol": 1, "thread": owner.to_str().unwrap(), "workspace": workspace,
        "program": body["program"], "sha256": hashes.program, "model": body["model"],
        "effort": body["effort"], "harness": body["harness"], "permissions": "restricted",
        "billing": if included { "included" } else { "approved" },
        "concurrency": body.get("concurrency").unwrap_or(&json!(4)),
        "writes": body.get("writes").unwrap_or(&json!([])), "retry_of": body["retry_of"],
        "no_effects": body.get("no_effects").unwrap_or(&json!(false)),
        "job": body["job"], "deadline_ms": body["deadline_ms"],
        "interactive":body.get("interactive").unwrap_or(&json!(false)),
        "continue_from":body["continue_from"],
        "prompt_sha256": hashes.prompt, "codex_sha256": cli,
    });
    let mut policy = policy;
    if let Some(class) = body.get("job_class") {
        policy["job_class"] = class.clone()
    }
    cmd.env("ORCHESTRATOR_AUTH", policy.to_string());
}
