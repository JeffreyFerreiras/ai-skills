#[path = "dialog/claude.rs"]
mod claude;
#[path = "dialog/codex.rs"]
mod codex;
#[path = "dialog/cursor.rs"]
mod cursor;
#[path = "dialog/protocol.rs"]
mod protocol;
#[path = "dialog/stdio.rs"]
mod stdio;
#[path = "dialog/transport.rs"]
mod transport;

use crate::{Request, Result, harness::Evidence, now, process::Tree, sha256, store::Store};
use protocol::{Observation, Session};
use serde_json::{Value, json};
use std::{
    collections::VecDeque,
    env,
    io::{self, Write},
    path::Path,
    sync::{Arc, OnceLock, mpsc},
    thread,
    time::{Duration, Instant},
};
use transport::Server;

type Delivery = (mpsc::Sender<&'static str>, thread::JoinHandle<Result<()>>);
type Child = Arc<OnceLock<Arc<Tree>>>;

struct Turn {
    id: String,
    message: String,
    text: String,
    delivered: bool,
    streaming: bool,
    preview: String,
}

struct Dialog<'a> {
    db: &'a mut Store,
    evidence: Evidence,
    delivery: Option<Delivery>,
    pending: VecDeque<Turn>,
}
impl Dialog<'_> {
    fn record(&mut self, kind: &'static str, done: bool) -> Result<()> {
        let code = (done && matches!(kind, "finished" | "blocked")).then_some(0);
        if let Some(event) = self.db.record(kind, &self.evidence, code, done)?
            && let Some((tx, _)) = &self.delivery
        {
            let _ = tx.send(event);
        }
        Ok(())
    }

    fn progress(&mut self, session: &Session, page: &Value) -> Result<()> {
        while let Some(turn) = self.pending.front_mut() {
            let observation = session.progress(page, &turn.message, &turn.text)?;
            if matches!(observation, Observation::Waiting) {
                break;
            }
            if !turn.delivered {
                self.db.dialog_step(&turn.id, "delivered", None)?;
                turn.delivered = true;
            }
            match observation {
                Observation::Answered(text) => {
                    self.db.dialog_step(&turn.id, "answered", Some(&text))?;
                    self.evidence.text = text;
                    self.evidence.complete = true;
                    self.pending.pop_front();
                    if self.evidence.blocked() {
                        self.record("blocked", false)?
                    }
                }
                Observation::Streaming(text) => {
                    if !turn.streaming {
                        self.db.dialog_step(&turn.id, "streaming", None)?;
                        turn.streaming = true;
                    }
                    let mut n = text.len().min(4096);
                    while !text.is_char_boundary(n) {
                        n -= 1
                    }
                    let prefix = &text[..n];
                    if !prefix.is_empty() && prefix != turn.preview {
                        self.db.dialog_preview(&turn.id, prefix)?;
                        turn.preview = prefix.to_owned();
                    }
                    break;
                }
                _ => break,
            }
        }
        Ok(())
    }

    fn serve(
        &mut self,
        server: &mut Server,
        session: &Session,
        due: Instant,
        database: &Path,
    ) -> Result<()> {
        loop {
            if Instant::now() >= due || self.db.cancelled()? {
                return Err("dialog stopped".into());
            }
            let command = self.db.dialog_next()?;
            let page = if !self.pending.is_empty() || command.is_some() {
                let page = session.history(server)?;
                self.progress(session, &page)?;
                page
            } else {
                Value::Null
            };
            if let Some(command) = command {
                let id = command["id"].as_str().ok_or("missing command ID")?;
                let kind = command["kind"].as_str().ok_or("missing command kind")?;
                let text = command["text"].as_str().ok_or("missing command text")?;
                if kind == "close" {
                    if self.pending.is_empty() {
                        self.db.dialog_step(id, "sending", None)?;
                        server.stop()?;
                        self.db.save_dialog_image(database)?;
                        self.db.dialog_step(id, "answered", Some("closed"))?;
                        return Ok(());
                    }
                } else {
                    let steer = kind == "steer";
                    if steer && (self.pending.len() != 1 || !self.pending[0].delivered) {
                        self.db.dialog_step(id, "failed", None)?;
                        continue;
                    }
                    let message = format!("msg_{id}");
                    if page["data"].as_array().is_none_or(|rows| {
                        rows.len() >= 96 || rows.iter().any(|m| m["id"] == message)
                    }) {
                        return Err("history full or message already used".into());
                    }
                    self.db.dialog_step(id, "sending", None)?;
                    session.post(server, &message, text, steer)?;
                    self.db.dialog_step(id, "accepted", None)?;
                    if steer {
                        session.interrupt(server, &message)?;
                        let old = self
                            .pending
                            .pop_front()
                            .ok_or("steering lost active turn")?;
                        self.db.dialog_step(&old.id, "interrupted", None)?;
                    }
                    self.pending.push_back(Turn {
                        id: id.into(),
                        message,
                        text: text.into(),
                        delivered: false,
                        streaming: false,
                        preview: String::new(),
                    });
                }
            }
            thread::sleep(Duration::from_millis(55));
        }
    }
}

fn watch(
    db: Store,
    child: Child,
    due: Instant,
    deadline: i64,
    done: mpsc::Receiver<()>,
) -> Result<Option<&'static str>> {
    loop {
        let state = if Instant::now() >= due || now() >= deadline {
            Some("timed-out")
        } else if db.cancelled()? {
            Some("cancelled")
        } else {
            None
        };
        if state.is_some() {
            if let Some(tree) = child.get() {
                tree.settle()?
            }
            return Ok(state);
        }
        let left = due.saturating_duration_since(Instant::now());
        if !matches!(
            done.recv_timeout(left.min(Duration::from_millis(35))),
            Err(mpsc::RecvTimeoutError::Timeout)
        ) {
            return Ok(None);
        }
    }
}

fn scope(r: &Request, owner: &str) -> Result<String> {
    let a: Value = serde_json::from_str(&env::var("ORCHESTRATOR_AUTH")?)?;
    let legacy = sha256(&serde_json::to_vec(&(
        owner,
        env::current_dir()?.canonicalize()?,
        &r.program,
        &a["sha256"],
        &r.model,
        &r.effort,
        &r.writes,
    ))?);
    if r.harness == crate::harness::Harness::Opencode {
        return Ok(legacy);
    }
    let profiles = [
        "USERPROFILE",
        "HOME",
        "APPDATA",
        "LOCALAPPDATA",
        "CODEX_HOME",
        "CLAUDE_CONFIG_DIR",
    ]
    .map(env::var_os);
    Ok(sha256(&serde_json::to_vec(&(
        legacy,
        r.harness,
        profiles,
        &a["cursor_script_sha256"],
    ))?))
}

fn isolation(db: &Path) -> Result<Vec<(String, String)>> {
    Ok(vec![
        (
            "OPENCODE_DB".into(),
            db.to_str().ok_or("invalid state directory")?.into(),
        ),
        ("OPENCODE_DISABLE_AUTOUPDATE".into(), "1".into()),
        ("OPENCODE_DISABLE_MODELS_FETCH".into(), "1".into()),
        ("OPENCODE_DISABLE_PROJECT_CONFIG".into(), "1".into()),
    ])
}

pub fn run(
    r: &Request,
    db: &mut Store,
    folder: &Path,
    owner: &str,
    due: Instant,
    background: bool,
    delivery: Option<Delivery>,
) -> Result<()> {
    let mut d = Dialog {
        db,
        evidence: Evidence::default(),
        delivery,
        pending: VecDeque::new(),
    };
    let child = Child::default();
    let due = due.min(
        Instant::now()
            + Duration::from_millis(d.db.remaining_ms()?.clamp(0, r.job_class.limit()) as u64),
    );
    let (stop, done) = mpsc::channel();
    let ctrl = Store::open(folder, owner, &r.job)?;
    let mut ready = false;
    let (result, interrupted) = thread::scope(|s| {
        let watcher = s.spawn(|| watch(ctrl, child.clone(), due, r.deadline_ms, done));
        let result = (|| -> Result<()> {
            let identity = scope(r, owner)?;
            let prior =
                d.db.dialog_begin(&identity, r.continue_from.as_deref(), &r.prompt)?;
            d.db.running()?;
            if d.db.cancelled()? || now() >= r.deadline_ms {
                return Err("stopped before launch".into());
            }
            if r.harness != crate::harness::Harness::Opencode {
                let started = || {
                    ready = true;
                    if background {
                        let _ = writeln!(
                            io::stdout(),
                            "{}",
                            json!({"job":r.job,"thread":owner,"deadline":r.deadline_ms})
                        );
                    }
                };
                return stdio::run(&mut d, r, prior.as_deref(), due, &child, started);
            }
            let scratch = tempfile::Builder::new()
                .prefix("dialog-")
                .tempdir_in(folder)?;
            let file = scratch.path().join("session.sqlite");
            if let Some(source) = r.continue_from.as_deref() {
                d.db.restore_dialog_image(source, &file)?;
            } else {
                rusqlite::Connection::open(&file)?.execute_batch("PRAGMA user_version=0;")?;
            }
            let mut server = Server::start(&r.program, due, child.clone(), &isolation(&file)?)?;
            let session = Session::open(&mut server, r, &identity, prior.as_deref())?;
            d.db.dialog_bind(session.id())?;
            d.evidence.session = Some(session.id().into());
            ready = true;
            if background {
                let _ = writeln!(
                    io::stdout(),
                    "{}",
                    json!({"job":r.job,"thread":owner,"deadline":r.deadline_ms})
                );
            }
            let result = d.serve(&mut server, &session, due, &file);
            drop(server);
            scratch.close()?;
            result
        })();
        drop(stop);
        (result, watcher.join())
    });
    let settled = child.get().is_none_or(|tree| tree.settle().is_ok());
    let failure = result
        .as_ref()
        .err()
        .map(|error| match error.to_string().as_str() {
            "dialog continuation denied" => "dialog continuation denied",
            "active execution not interrupted" => "active execution not interrupted",
            "steering input no longer pending" => "steering input no longer pending",
            "assistant identity or provider failure" => "assistant identity or provider failure",
            "unexpected tool or part" => "unexpected tool or part",
            "invalid inbox acknowledgment" => "invalid inbox acknowledgment",
            "ambiguous session response" => "ambiguous session response",
            "incomplete response" => "incomplete response",
            "unexpected OpenCode server identity" => "unexpected OpenCode server identity",
            "unverified session binding" => "unverified session binding",
            "OpenCode API returned HTTP 400" => "invalid OpenCode request",
            "OpenCode API returned HTTP 404" => "OpenCode session unavailable",
            "OpenCode API returned HTTP 500" => "OpenCode server error",
            "invalid dialog transition or reply" => "invalid dialog transition or reply",
            _ if ready => "dialog stopped before confirmed close",
            _ => "dialog startup or continuation refused",
        });
    let kind = if !settled {
        "unknown"
    } else if now() >= r.deadline_ms || Instant::now() >= due {
        "timed-out"
    } else if d.db.cancelled()? {
        "cancelled"
    } else {
        match (result, interrupted) {
            (_, Ok(Ok(Some(state)))) => state,
            (Ok(()), Ok(Ok(None))) => {
                if d.evidence.blocked() {
                    "blocked"
                } else {
                    "finished"
                }
            }
            (Err(_), _) if !ready || d.evidence.error.is_some() => "failed",
            _ => "unknown",
        }
    };
    if !matches!(kind, "finished" | "blocked") {
        d.evidence.complete = false;
        d.evidence.text.clear();
        d.evidence.error = d
            .evidence
            .error
            .or(failure)
            .or(Some("dialog stopped before confirmed close"));
    }
    d.record(kind, true)?;
    if let Some((tx, worker)) = d.delivery {
        drop(tx);
        worker.join().map_err(|_| "notification thread failed")??;
    }
    if !background {
        println!("{}", d.db.receive()?)
    }
    if background && !ready {
        return Err(d
            .evidence
            .error
            .unwrap_or("dialog startup or continuation refused")
            .into());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn isolation_pins_the_provider_database_and_disables_network_services() {
        let db = Path::new(r"C:\state\opencode.db");
        assert_eq!(
            isolation(db).unwrap(),
            vec![
                ("OPENCODE_DB".into(), r"C:\state\opencode.db".into()),
                ("OPENCODE_DISABLE_AUTOUPDATE".into(), "1".into()),
                ("OPENCODE_DISABLE_MODELS_FETCH".into(), "1".into()),
                ("OPENCODE_DISABLE_PROJECT_CONFIG".into(), "1".into()),
            ]
        );
    }
}
