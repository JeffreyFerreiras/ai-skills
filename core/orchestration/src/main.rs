mod contract;
mod dialog;
mod harness;
mod policy;
mod process;
mod store;
mod supervisor;
mod trace;

use contract::{Request, monotonic, sha256, valid_id};
use policy::pin_cli;
use std::{
    env,
    io::{self, BufRead, Read, Write},
    os::windows::process::CommandExt,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    time::{SystemTime, UNIX_EPOCH},
};
use store::Store;
type Result<T> = std::result::Result<T, Box<dyn std::error::Error + Send + Sync>>;
fn now() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis() as i64
}

fn executable(p: &Path) -> bool {
    policy::local(p) && p.extension().is_some_and(|s| s.eq_ignore_ascii_case("exe")) && p.is_file()
}

fn notification_origin() -> bool {
    if env::var("CODEX_INTERNAL_ORIGINATOR_OVERRIDE").as_deref() == Ok("Codex Desktop") {
        return true;
    }
    env::var("HC_TERMINAL_ID").is_ok_and(|id| {
        id.strip_prefix('t').is_some_and(|suffix| {
            !suffix.is_empty()
                && suffix
                    .bytes()
                    .all(|c| c.is_ascii_digit() || c.is_ascii_lowercase())
        })
    }) && env::var("HC_TERMINAL_SOCKET").is_ok_and(|socket| {
        socket
            .strip_prefix(r"\\.\pipe\")
            .is_some_and(|name| !name.is_empty())
    }) && env::var("HC_SCOPE").is_ok_and(|scope| !scope.trim().is_empty())
}

fn submit(bytes: &[u8]) -> Result<()> {
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::Foundation::{HANDLE_FLAG_INHERIT, SetHandleInformation};
    for handle in [
        io::stdin().as_raw_handle(),
        io::stdout().as_raw_handle(),
        io::stderr().as_raw_handle(),
    ] {
        unsafe {
            SetHandleInformation(handle, HANDLE_FLAG_INHERIT, 0);
        }
    }
    let mut child = Command::new(env::current_exe()?)
        .arg("supervise")
        .env(
            "ORCHESTRATOR_CEILING",
            contract::dispatch_limit().to_string(),
        )
        .creation_flags(windows_sys::Win32::System::Threading::CREATE_NO_WINDOW)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()?;
    child.stdin.take().unwrap().write_all(bytes)?;
    let mut line = String::new();
    io::BufReader::new(child.stdout.take().unwrap()).read_line(&mut line)?;
    if line.is_empty() {
        return Err("no launch receipt; inspect job before doing anything else".into());
    }
    let receipt: serde_json::Value = serde_json::from_str(&line)?;
    if let Some(message) = receipt["error"].as_str() {
        return Err(message.to_owned().into());
    }
    print!("{line}");
    Ok(())
}
fn cli() -> Result<()> {
    let tick = monotonic();
    let utc = now();
    let mut args = env::args().skip(1);
    let op = args.next().unwrap_or_default();
    if op == "probe" {
        println!("{}", harness::probe());
        return Ok(());
    }
    if op == "--help" || op.is_empty() {
        println!(
            "orchestrator probe | run|submit < request.json (requires ORCHESTRATOR_AUTH) | receive|cancel|remove|dialog|watch JOB | steer|follow JOB ID < text | close|dialog-ack JOB ID | claim JOB EVENT TOKEN | ack JOB EVENT [TOKEN] | pending | recover"
        );
        return Ok(());
    }
    let owner = env::var("CODEX_THREAD_ID")?;
    if owner == "00000000-0000-0000-0000-000000000000"
        || !valid_id(&owner.replace('-', ""))
        || owner.len() != 36
        || ![8, 13, 18, 23].iter().all(|&i| owner.as_bytes()[i] == b'-')
    {
        return Err("invalid thread ID".into());
    }
    let folder = if let Some(dir) = env::var_os("ORCHESTRATOR_STATE") {
        PathBuf::from(dir)
    } else {
        PathBuf::from(env::var_os("LOCALAPPDATA").ok_or("LOCALAPPDATA missing")?)
            .join("ai-skills/orchestration-prototype-v2")
    };
    if !policy::local(&folder) {
        return Err("absolute state directory required".into());
    }
    if matches!(op.as_str(), "run" | "submit" | "supervise") {
        let mut buf = vec![];
        io::stdin().take(1_048_577).read_to_end(&mut buf)?;
        if buf.len() > 1_048_576 {
            return Err("packet too large".into());
        }
        let r: Request = serde_json::from_slice(&buf)
            .map_err(|_| "invalid_packet: malformed request or unsupported fields")?;
        if !executable(&r.program) {
            return Err("missing_worker: missing worker executable".into());
        }
        if !valid_id(&r.job)
            || r.job == "00000000000000000000000000000000"
            || r.prompt.trim().is_empty()
            || r.prompt.contains('\0')
            || r.model.is_empty()
            || r.model.starts_with('-')
            || !r
                .model
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || b"/-._".contains(&c))
            || !(matches!(
                r.effort.as_str(),
                "low" | "medium" | "high" | "xhigh" | "max"
            ) || (r.harness == harness::Harness::Cursor && r.effort == "default"))
        {
            return Err("invalid_request: invalid request, model or effort".into());
        }
        let notify = if r.notify {
            let path = PathBuf::from(
                env::var_os("ORCHESTRATOR_CODEX")
                    .ok_or("missing_cli: missing trusted Codex executable")?,
            );
            if !executable(&path) {
                return Err("missing_cli: missing trusted Codex executable".into());
            }
            if !notification_origin() {
                return Err("expected Codex Desktop or a local Herdr terminal".into());
            }
            Some(path)
        } else if op == "run" {
            None
        } else {
            return Err(
                "notify_required: background requests require completion notices".into(),
            );
        };
        let parent = if op == "supervise" {
            env::var("ORCHESTRATOR_CEILING")
                .ok()
                .map(|s| s.parse::<i64>())
                .transpose()?
        } else {
            None
        };
        contract::start_budget(utc, tick, r.deadline_ms, parent, r.job_class)?;
        let _approved_images = policy::authorize(&r, &owner, notify.as_deref())?;
        if op == "submit" {
            harness::launch(&r)?;
            return submit(&buf);
        }
        let db = Store::open(&folder, &owner, &r.job)?;
        return supervisor::run(r, db, &folder, &owner, notify, op == "supervise");
    }
    let id = args.next().unwrap_or_default();
    if !matches!(op.as_str(), "pending" | "recover") && !valid_id(&id) {
        return Err("expected job ID".into());
    }
    let mut db = Store::open(&folder, &owner, &id)?;
    match op.as_str() {
        "pending" => println!("{}", db.pending()?),
        "recover" => println!("{}", db.recover()?),
        "receive" => println!("{}", db.receive()?),
        "dialog" if args.next().is_none() => println!("{}", db.dialog_read()?),
        "watch" if args.next().is_none() => {
            let mut previous = serde_json::Value::Null;
            let start = std::time::Instant::now();
            loop {
                let current = db.receive()?;
                let mut snapshot = db.dialog_read()?;
                snapshot["state"] = current["state"].clone();
                if snapshot != previous {
                    writeln!(io::stdout().lock(), "{snapshot}")?;
                    previous = snapshot;
                }
                if current["settled"].is_number() || current["state"] == "unknown" {
                    break;
                }
                if start.elapsed().as_secs() > (contract::MAX_DEADLINE_MS / 1000) as u64 {
                    return Err("watch expired".into());
                }
                std::thread::sleep(std::time::Duration::from_millis(150));
            }
        }
        "steer" | "follow" | "close" | "dialog-ack" => {
            let command = args.next().ok_or("expected command ID")?;
            if args.next().is_some()
                || !valid_id(&command)
                || command == "00000000000000000000000000000000"
            {
                return Err("invalid command ID".into());
            }
            if op == "dialog-ack" {
                db.dialog_ack(&command)?;
            } else {
                let mut text = String::new();
                if op != "close" {
                    io::stdin().take(16 * 1024 + 1).read_to_string(&mut text)?;
                    if text.len() > 16 * 1024 {
                        return Err("command too long".into());
                    }
                }
                policy::control(&owner, &id, &command, &op, &text)?;
                println!("{}", db.dialog_send(&command, &op, &text)?);
            }
        }
        "claim" | "ack" => {
            let kind = args.next().ok_or("expected event")?;
            let token = args.next();
            if args.next().is_some()
                || token
                    .as_deref()
                    .is_some_and(|s| !valid_id(s) || s == "00000000000000000000000000000000")
            {
                return Err("invalid claim token".into());
            }
            match (op.as_str(), token.as_deref()) {
                ("claim", Some(t)) => println!("{}", db.claim(&kind, t)?),
                ("claim", None) => return Err("expected claim token".into()),
                (_, Some(t)) => db.ack_claim(&kind, Some(t))?,
                (_, None) => db.ack(&kind)?,
            }
        }
        "remove" if args.next().is_none() => db.remove()?,
        "cancel" => db.cancel()?,
        _ => return Err("unsupported operation".into()),
    }
    Ok(())
}
fn main() {
    if let Err(e) = cli() {
        if env::args().nth(1).as_deref() == Some("supervise") {
            println!("{}", serde_json::json!({"error":e.to_string()}));
        } else {
            eprintln!("{e}");
        }
        std::process::exit(1)
    }
}
