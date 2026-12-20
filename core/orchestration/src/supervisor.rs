use crate::{
    Request, Result,
    harness::{self, Evidence},
    now,
    process::{Pipes, Tree},
    store::Store,
    trace,
};
use std::{
    io::{Read, Write},
    path::{Path, PathBuf},
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};

const LINE_LIMIT: usize = 1 << 20;
const OUTPUT_LIMIT: usize = 8 << 20;

enum Stream {
    Line(Vec<u8>),
    Eof,
    Truncated,
    PipeError,
}

fn drain(mut pipe: impl Read, tx: mpsc::SyncSender<Stream>) {
    let mut buf = [0; 8192];
    let mut line = Vec::new();
    let mut total = 0;
    loop {
        let n = match pipe.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => n,
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(_) => {
                let _ = tx.send(Stream::PipeError);
                return;
            }
        };
        for part in buf[..n].split_inclusive(|c| *c == b'\n') {
            total += part.len();
            if total > OUTPUT_LIMIT || line.len() + part.len() > LINE_LIMIT {
                let _ = tx.send(Stream::Truncated);
                let _ = std::io::copy(&mut pipe, &mut std::io::sink());
                return;
            }
            line.extend_from_slice(part);
            if part.ends_with(b"\n") && tx.send(Stream::Line(std::mem::take(&mut line))).is_err() {
                return;
            }
        }
    }
    if !line.is_empty() {
        let _ = tx.send(Stream::Line(line));
    }
    let _ = tx.send(Stream::Eof);
}

fn discard(mut reader: std::io::PipeReader) {
    thread::spawn(move || {
        let _ = std::io::copy(&mut reader, &mut std::io::sink());
    });
}

// Drain stderr, but keep only a category. Diagnostics can contain secrets.
fn diagnostic(mut reader: std::io::PipeReader) -> thread::JoinHandle<Option<&'static str>> {
    thread::spawn(move || {
        let mut bytes = Vec::new();
        let _ = Read::by_ref(&mut reader).take(8192).read_to_end(&mut bytes);
        let _ = std::io::copy(&mut reader, &mut std::io::sink());
        let text = String::from_utf8_lossy(&bytes);
        if text.contains("Authentication required") {
            Some("authentication_required")
        } else if text.contains("could not resume") {
            Some("resume_failed")
        } else if !text.trim().is_empty() {
            Some("diagnostic")
        } else {
            None
        }
    })
}

fn queue(
    cli: &Path,
    owner: &str,
    job: &str,
    event: &str,
) -> Result<(&'static str, Option<&'static str>)> {
    let msg = format!(
        "Orchestrator job {job} {event}. Retrieve its verified report with scripts/rust-job.ps1 receive -Job {job} -Event {event} and relay it here."
    );
    let args = ["queue", "--thread", owner, "--message", &msg, "--resume"].map(String::from);
    let Ok(pin) = crate::pin_cli(cli) else {
        return Ok(("not-sent", Some("queue_error")));
    };
    trace::mark("queue_start");
    let Ok((process, pipes)) = Tree::create(cli, &args, &[]) else {
        trace::mark("queue_return");
        return Ok(("not-sent", Some("queue_error")));
    };
    drop(pin);
    discard(pipes.out);
    let warning = diagnostic(pipes.err);
    drop(pipes.input);
    process.resume()?;
    let started = Instant::now();
    while started.elapsed() < Duration::from_secs(15) {
        if let Some(code) = process.exit()? {
            trace::mark("queue_return");
            process.settle()?;
            return Ok((
                if code == 0 { "accepted" } else { "uncertain" },
                match warning.join() {
                    Ok(None) => None,
                    Ok(Some("resume_failed")) => Some("resume_failed"),
                    _ => Some("diagnostic"),
                },
            ));
        }
        thread::sleep(Duration::from_millis(10));
    }
    trace::mark("queue_return");
    process.settle()?;
    Ok(("uncertain", Some("queue_timeout")))
}

// Queue delivery cannot occupy the worker deadline loop.
fn notifier(
    store: Store,
    cli: PathBuf,
    owner: String,
    job: String,
) -> (mpsc::Sender<&'static str>, thread::JoinHandle<Result<()>>) {
    let (tx, rx) = mpsc::channel::<&'static str>();
    let handle = thread::spawn(move || {
        for kind in rx {
            if store.delivery(kind, "sending")? {
                let (result, warning) =
                    queue(&cli, &owner, &job, kind).unwrap_or(("uncertain", Some("queue_error")));
                store.finish_delivery(kind, result, warning)?;
            }
        }
        Ok(())
    });
    (tx, handle)
}

// The tree owner must not block on parsing, storage contention, or delivery.
// Dropping the sender on any supervisor error also requests termination.
fn monitor(
    tree: Tree,
    due: Instant,
    deadline: i64,
    cancel: mpsc::Receiver<()>,
) -> Result<(Option<&'static str>, Option<u32>)> {
    loop {
        let code = tree.exit()?;
        let interrupted = if Instant::now() >= due || now() >= deadline {
            Some("timed-out")
        } else if !matches!(cancel.try_recv(), Err(mpsc::TryRecvError::Empty)) {
            Some("cancelled")
        } else {
            None
        };
        if interrupted.is_some() || code.is_some() {
            if code.is_some() {
                trace::mark("worker_exit");
            }
            trace::mark("termination_start");
            tree.settle()?;
            trace::mark("worker_exit");
            return Ok((interrupted, code));
        }
        thread::sleep(Duration::from_millis(5));
    }
}

pub fn run(
    r: Request,
    mut db: Store,
    folder: &Path,
    owner: &str,
    notify: Option<PathBuf>,
    background: bool,
) -> Result<()> {
    let start = Instant::now();
    let remaining = r.deadline_ms.saturating_sub(now());
    if !(1..=r.job_class.limit()).contains(&remaining) {
        return Err("expired or invalid deadline".into());
    }
    let due = start + Duration::from_millis(remaining as u64);
    let spec = harness::launch(&r)?;
    let receipt = || {
        // Loss of the submitter must not abort a running job.
        let _ = writeln!(
            std::io::stdout(),
            "{}",
            serde_json::json!({"job":r.job,"thread":owner,"deadline":r.deadline_ms})
        );
    };
    let queue_store = notify
        .map(|cli| Store::open(folder, owner, &r.job).map(|store| (store, cli)))
        .transpose()?;
    if !db.reserve(&r)? {
        if background {
            receipt();
        } else {
            println!("{}", trace::attach(db.receive()?));
        }
        return Ok(());
    }
    let delivery =
        queue_store.map(|(store, cli)| notifier(store, cli, owner.into(), r.job.clone()));
    let send = |kind| {
        if let Some((tx, _)) = &delivery {
            let _ = tx.send(kind);
        }
    };
    let mut evidence = Evidence {
        expected: Some((r.model.clone(), r.effort.clone())),
        ..Evidence::default()
    };
    if r.interactive {
        return crate::dialog::run(&r, &mut db, folder, owner, due, background, delivery);
    }
    let outcome = thread::scope(|scope| -> Result<(&'static str, Option<u32>)> {
        let due = due.min(
            Instant::now()
                + Duration::from_millis(db.remaining_ms()?.clamp(0, r.job_class.limit()) as u64),
        );
        if Instant::now() >= due || now() >= r.deadline_ms {
            return Ok(("timed-out", None));
        }
        let (
            tree,
            Pipes {
                mut input,
                out,
                err,
            },
        ) = Tree::create(&r.program, &spec.args, &spec.env)?;
        let (tx, rx) = mpsc::sync_channel(8);
        thread::spawn(move || drain(out, tx));
        let diagnostics = diagnostic(err);
        if let Err(err) = db.running() {
            tree.settle()?;
            if db.cancelled()? {
                return Ok(("cancelled", None));
            }
            return Err(err);
        }
        if db.cancelled()? {
            tree.settle()?;
            return Ok(("cancelled", None));
        }
        if Instant::now() >= due || now() >= r.deadline_ms {
            tree.settle()?;
            return Ok(("timed-out", None));
        }
        tree.resume()?;
        let (cancel, requests) = mpsc::channel();
        let watcher = scope.spawn(move || monitor(tree, due, r.deadline_ms, requests));
        let writer = thread::spawn(move || input.write_all(&spec.input));
        if background {
            receipt();
        }
        let mut ended = None;
        let mut eof = false;
        let mut announced = false;
        let mut cancelled = false;
        let mut check_cancel = Instant::now();
        loop {
            if watcher.is_finished() {
                let end = ended.get_or_insert_with(Instant::now);
                if eof {
                    break;
                }
                if end.elapsed() > Duration::from_secs(1) {
                    evidence.error = Some("pipe did not drain");
                    evidence.complete = false;
                    break;
                }
            } else if !cancelled && Instant::now() >= check_cancel {
                if db.cancelled()? {
                    cancelled = true;
                    let _ = cancel.send(());
                }
                check_cancel = Instant::now() + Duration::from_millis(40);
            }
            if eof {
                thread::sleep(Duration::from_millis(5));
                continue;
            }
            match rx.recv_timeout(Duration::from_millis(10)) {
                Ok(Stream::Line(line)) => {
                    if line.iter().all(u8::is_ascii_whitespace) {
                        continue;
                    }
                    evidence.event(r.harness, &line);
                    if !announced && (evidence.blocked() || evidence.complete) {
                        trace::mark("receipt");
                    }
                    if !announced
                        && !cancelled
                        && evidence.blocked()
                        && !watcher.is_finished()
                        && Instant::now() < due
                        && now() < r.deadline_ms
                    {
                        announced = true;
                        if let Some(event) = db.record("blocked", &evidence, None, false)? {
                            trace::mark("commit");
                            send(event)
                        }
                    }
                }
                Ok(Stream::Eof) => eof = true,
                Err(mpsc::RecvTimeoutError::Timeout) => {}
                Ok(Stream::Truncated) => {
                    eof = true;
                    evidence.truncated = true;
                    evidence.complete = false;
                    evidence.error = Some("output truncated");
                }
                Ok(Stream::PipeError) | Err(mpsc::RecvTimeoutError::Disconnected) => {
                    eof = true;
                    evidence.complete = false;
                    evidence.error = Some("output pipe error");
                }
            }
        }
        let (interrupted, code) = watcher.join().map_err(|_| "worker monitor failed")??;
        if let Some(kind) = interrupted {
            return Ok((kind, code));
        }
        if !matches!(writer.join(), Ok(Ok(()))) && evidence.error.is_none() {
            evidence.error = Some("input pipe error");
        }
        if code != Some(0) && matches!(diagnostics.join(), Ok(Some("authentication_required"))) {
            evidence.error = Some("authentication required");
        }
        // A clean exit after a verified question leaves that question open
        // even when the worker omitted the terminal event. Never mark it complete.
        if code == Some(0) && evidence.blocked() && !evidence.complete {
            evidence.error = Some("incomplete evidence");
            return Ok(("blocked", code));
        }
        if evidence.error.is_none() {
            if code != Some(0) {
                evidence.error = Some("unsuccessful exit");
            } else if !evidence.complete
                || evidence.session.is_none()
                || evidence.text.trim().is_empty()
            {
                evidence.error = Some("incomplete evidence");
            }
        }
        Ok((
            if evidence.error.is_some() {
                "failed"
            } else if evidence.blocked() {
                "blocked"
            } else {
                "finished"
            },
            code,
        ))
    });
    let (kind, code) = match outcome {
        Ok(pair) => pair,
        Err(_) => {
            evidence.error = Some("supervision failed; verify effects");
            ("unknown", None)
        }
    };
    trace::mark("receipt");
    if let Some(event) = db.record(kind, &evidence, code, true)? {
        trace::mark("commit");
        send(event)
    }
    if let Some((tx, handle)) = delivery {
        drop(tx);
        handle.join().map_err(|_| "notification thread failed")??;
    }
    if !background {
        println!("{}", trace::attach(db.receive()?))
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn read_failure_is_not_output_truncation() {
        struct Broken;
        impl Read for Broken {
            fn read(&mut self, _: &mut [u8]) -> std::io::Result<usize> {
                Err(std::io::ErrorKind::BrokenPipe.into())
            }
        }
        let (tx, rx) = mpsc::sync_channel(2);
        drain(Broken, tx);
        assert!(matches!(rx.recv(), Ok(Stream::PipeError)));
    }
}
