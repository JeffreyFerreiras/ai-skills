use super::{Child, Dialog, claude, codex, cursor};
use crate::{
    Request, Result,
    harness::{Harness, Launch},
    process::{Pipes, Tree},
};
use serde_json::Value;
use std::{
    io::{self, BufRead, BufReader, Read, Write},
    sync::{Arc, mpsc},
    thread,
    time::{Duration, Instant},
};

pub(super) enum Event {
    Write(Value),
    Ready(String),
    Accepted,
    Delivered,
    Preview(String),
    Answer(String),
    Steered,
    Discarded,
    Failed(&'static str),
}
pub(super) trait Wire: Sized {
    fn open(r: &Request, prior: Option<&str>) -> Result<(Self, Launch)>;
    fn begin(&mut self) -> Result<Vec<Event>>;
    fn send(&mut self, id: &str, text: &str, steer: bool) -> Result<Vec<Event>>;
    fn receive(&mut self, msg: Value) -> Result<Vec<Event>>;
}

pub(super) fn uuid(id: &str) -> bool {
    id.len() == 36
        && id != "00000000-0000-0000-0000-000000000000"
        && id.bytes().enumerate().all(|(i, b)| {
            if matches!(i, 8 | 13 | 18 | 23) {
                b == b'-'
            } else {
                b.is_ascii_hexdigit()
            }
        })
}

fn frames(reader: impl Read, tx: mpsc::SyncSender<Value>) {
    let mut input = BufReader::new(reader.take(64 << 20));
    const MAX: u64 = 4 << 20;
    loop {
        let mut line = Vec::new();
        if !matches!(
            input.by_ref().take(MAX + 1).read_until(b'\n', &mut line),
            Ok(1..)
        ) || line.len() > MAX as usize
            || line.last() != Some(&b'\n')
        {
            return;
        }
        let Ok(msg) = serde_json::from_slice::<Value>(&line) else {
            return;
        };
        if !msg.is_object() || tx.send(msg).is_err() {
            return;
        }
    }
}

#[derive(Default)]
struct State {
    ready: bool,
    active: Option<String>,
    steering: Option<String>,
    delivered: bool,
    streaming: bool,
    preview: String,
}
impl State {
    fn active(&self) -> Result<&str> {
        self.active
            .as_deref()
            .ok_or_else(|| "unsolicited provider event".into())
    }
    fn apply(
        &mut self,
        d: &mut Dialog<'_>,
        input: &mut impl Write,
        events: Vec<Event>,
        prior: Option<&str>,
        started: &mut impl FnMut(),
    ) -> Result<()> {
        use Event::*;
        for e in events {
            match e {
                Write(value) => {
                    let bytes = serde_json::to_vec(&value)?;
                    if bytes.len() > 1 << 20 {
                        return Err("provider input too large".into());
                    }
                    input.write_all(&bytes)?;
                    input.write_all(b"\n")?;
                    input.flush()?;
                }
                Ready(session) if !self.ready && prior.is_none_or(|id| id == session) => {
                    d.db.dialog_bind(&session)?;
                    d.evidence.session = Some(session);
                    self.ready = true;
                    started();
                }
                Accepted if self.steering.is_none() => {
                    d.db.dialog_step(self.active()?, "accepted", None)?
                }
                Delivered if self.steering.is_none() => {
                    d.db.dialog_step(self.active()?, "delivered", None)?;
                    self.delivered = true;
                }
                Preview(text) if self.delivered => {
                    if text.len() > 65536 {
                        return Err("provider preview too large".into());
                    }
                    if !self.streaming {
                        d.db.dialog_step(self.active()?, "streaming", None)?;
                        self.streaming = true;
                    }
                    let mut n = text.len().min(4096);
                    while !text.is_char_boundary(n) {
                        n -= 1
                    }
                    if n != 0 && self.preview != text[..n] {
                        d.db.dialog_preview(self.active()?, &text[..n])?;
                        self.preview = text[..n].to_owned();
                    }
                }
                Steered if self.delivered => {
                    let next = self.steering.take().ok_or("unsolicited correction")?;
                    d.db.dialog_step(self.active()?, "interrupted", None)?;
                    d.db.dialog_step(&next, "accepted", None)?;
                    d.db.dialog_step(&next, "delivered", None)?;
                    self.active = Some(next);
                    self.streaming = false;
                    self.preview.clear();
                }
                Discarded => {
                    let next = self
                        .steering
                        .take()
                        .ok_or("unexpected correction rejection")?;
                    d.db.dialog_step(&next, "failed", None)?;
                }
                Answer(text) if self.delivered && self.steering.is_none() => {
                    d.db.dialog_step(self.active()?, "answered", Some(&text))?;
                    d.evidence.text = text;
                    d.evidence.complete = true;
                    self.active = None;
                    self.delivered = false;
                    self.streaming = false;
                    self.preview.clear();
                    if d.evidence.blocked() {
                        d.record("blocked", false)?
                    }
                }
                Failed(reason) => {
                    if let Some(id) = self.active.as_deref() {
                        d.db.dialog_step(id, "failed", None)?;
                    }
                    d.evidence.error = Some(reason);
                    return Err(reason.into());
                }
                _ => return Err("unexpected provider transition".into()),
            }
        }
        Ok(())
    }
}

fn drive<W: Wire>(
    d: &mut Dialog<'_>,
    r: &Request,
    prior: Option<&str>,
    due: Instant,
    child: &Child,
    mut started: impl FnMut(),
) -> Result<()> {
    let (mut adapter, launch) = W::open(r, prior)?;
    if !launch.input.is_empty() {
        return Err("dialog expected a streaming transport".into());
    }
    let (
        worker,
        Pipes {
            mut input,
            out,
            err,
        },
    ) = Tree::create(&r.program, &launch.args, &launch.env)?;
    let tree = Arc::new(worker);
    child
        .set(tree.clone())
        .map_err(|_| "duplicate provider process")?;
    let (tx, rx) = mpsc::sync_channel(4);
    thread::Builder::new().spawn(move || frames(out, tx))?;
    thread::Builder::new().spawn(move || {
        let _ = io::copy(&mut err.take(16 << 20), &mut io::sink());
    })?;
    if d.db.cancelled()? || Instant::now() >= due {
        return Err("cancelled before provider startup".into());
    }
    tree.resume()?;
    let mut state = State::default();
    state.apply(d, &mut input, adapter.begin()?, prior, &mut started)?;
    let mut check = Instant::now();
    while Instant::now() < due {
        if Instant::now() >= check {
            check = Instant::now() + Duration::from_millis(35);
            if !state.ready && tree.exit()?.is_some() {
                return Err("provider startup failed".into());
            }
            if state.ready
                && state.steering.is_none()
                && let Some(cmd) = d.db.dialog_next()?
            {
                let kind = cmd["kind"].as_str().ok_or("missing command kind")?;
                let id = cmd["id"].as_str().ok_or("missing command ID")?;
                let text = cmd["text"].as_str().ok_or("missing input")?;
                match kind {
                    "close" if state.active.is_none() => {
                        d.db.dialog_step(id, "sending", None)?;
                        drop(input);
                        let grace = due.min(Instant::now() + Duration::from_millis(750));
                        while Instant::now() < grace && tree.exit()?.is_none() {
                            thread::sleep(Duration::from_millis(10));
                        }
                        tree.settle()?;
                        d.db.dialog_step(id, "answered", Some("closed"))?;
                        return Ok(());
                    }
                    "steer" if !state.delivered => d.db.dialog_step(id, "failed", None)?,
                    "steer" | "prompt" | "follow" if kind == "steer" || state.active.is_none() => {
                        let steer = kind == "steer";
                        d.db.dialog_step(id, "sending", None)?;
                        if steer {
                            state.steering = Some(id.into())
                        } else {
                            state.active = Some(id.into())
                        }
                        let events = adapter.send(id, text, steer)?;
                        state.apply(d, &mut input, events, prior, &mut started)?;
                    }
                    "follow" | "close" => {}
                    _ => return Err("unexpected command".into()),
                }
            }
        }
        match rx.recv_timeout(Duration::from_millis(15)) {
            Ok(msg) => state.apply(d, &mut input, adapter.receive(msg)?, prior, &mut started)?,
            Err(mpsc::RecvTimeoutError::Timeout) => {}
            Err(_) => return Err("provider closed or invalid stream".into()),
        }
    }
    Err("dialog deadline reached".into())
}

pub(super) fn run(
    d: &mut Dialog<'_>,
    r: &Request,
    prior: Option<&str>,
    due: Instant,
    child: &Child,
    started: impl FnMut(),
) -> Result<()> {
    match r.harness {
        Harness::Codex => drive::<codex::Adapter>(d, r, prior, due, child, started),
        Harness::Claude => drive::<claude::Adapter>(d, r, prior, due, child, started),
        Harness::Cursor => drive::<cursor::Adapter>(d, r, prior, due, child, started),
        Harness::Opencode => unreachable!(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::io::Cursor;

    #[test]
    fn uuid_accepts_hyphenated_hex_in_either_case() {
        assert!(uuid("123e4567-e89b-12d3-a456-426614174000"));
        assert!(uuid("123E4567-E89B-12D3-A456-426614174000"));
    }

    #[test]
    fn uuid_rejects_nil_misplaced_separators_and_non_hex() {
        assert!(!uuid("00000000-0000-0000-0000-000000000000"));
        assert!(!uuid("123e4567xe89b-12d3-a456-426614174000"));
        assert!(!uuid("123e4567-e89b-12d3-a456426614174000"));
        assert!(!uuid("123e4567-e89b-12d3-a456-42661417400g"));
        assert!(!uuid("123e4567-e89b-12d3-a456-42661417400"));
        assert!(!uuid("123e4567-e89b-12d3-a456-4266141740000"));
        assert!(!uuid("123e4567e89b12d3a456426614174000"));
        assert!(!uuid(""));
    }

    fn framed(input: &str) -> Vec<Value> {
        let (tx, rx) = mpsc::sync_channel(8);
        frames(Cursor::new(input.as_bytes()), tx);
        rx.iter().collect()
    }

    #[test]
    fn frames_delivers_complete_object_lines_in_order() {
        let got = framed("{\"type\":\"a\"}\n{\"type\":\"b\",\"n\":2}\n");
        assert_eq!(got, vec![json!({"type": "a"}), json!({"type": "b", "n": 2})]);
    }

    #[test]
    fn frames_stops_at_non_object_malformed_or_unterminated_input() {
        assert!(framed("1\n{\"type\":\"a\"}\n").is_empty());
        assert!(framed("not json\n{\"type\":\"a\"}\n").is_empty());
        assert!(framed("{\"type\":\"a\"}").is_empty());
        assert!(framed("").is_empty());
    }
}
