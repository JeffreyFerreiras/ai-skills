"""Send one authorized local Codex Desktop wake per assigned worker turn."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import socket
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path


def identity(value: str) -> str:
    parsed = uuid.UUID(value)
    if str(parsed) != value or not parsed.int:
        raise ValueError("expected a canonical nonzero UUID")
    return value


def desktop() -> tuple[str, str]:
    if (os.getenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE") != "Codex Desktop"
            or os.getenv("HC_TERMINAL_ID") or os.getenv("HERDR_ENV") == "1"):
        raise ValueError("requires local Codex Desktop outside Herdr")
    thread = identity(os.getenv("CODEX_THREAD_ID", ""))
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    context = [socket.gethostname(), str(Path.home()), str(home.resolve())]
    return thread, hashlib.sha256(json.dumps(context).encode()).hexdigest()


def local_path(path: Path) -> Path:
    if not path.is_absolute() or str(path).startswith(("//", "\\\\")) or path.resolve(strict=True) != path:
        raise ValueError("use a canonical absolute local path without links")
    return path


def verify_cli(path: Path, digest: str) -> None:
    if not local_path(path).is_file() or (os.name == "nt" and path.suffix.lower() != ".exe"):
        raise ValueError("expected a native executable")
    with path.open("rb") as binary:
        if hashlib.file_digest(binary, "sha256").hexdigest() != digest.lower():
            raise ValueError("Codex CLI pin mismatch")


def journal(directory: Path, create: bool) -> sqlite3.Connection:
    path = local_path(directory) / "wakes.sqlite3"
    if os.name != "nt" and (directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o077):
        raise ValueError("require a private directory owned by this user")
    if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)):
        raise ValueError("invalid journal path")
    mode = "rwc" if create else "rw"
    db = sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, isolation_level=None)
    db.row_factory = sqlite3.Row
    return db


PUBLIC = "job, parent, worker, turn, speed, event, delivery, acknowledged, closed"


def require_owner(db, parent, context):
    if db.execute("SELECT 1 FROM jobs WHERE parent!=? OR context!=?", (parent, context)).fetchone():
        raise ValueError("another parent or Desktop context owns this journal")


def reserve(db, args, parent, context):
    verify_cli(args.codex, args.sha256)
    job = secrets.token_hex(16)
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                job TEXT PRIMARY KEY, parent TEXT, context TEXT, cli TEXT, digest TEXT, speed TEXT,
                worker TEXT, turn TEXT, event TEXT, receipt_hash TEXT, delivery TEXT DEFAULT 'reserved',
                acknowledged INTEGER DEFAULT 0, closed INTEGER DEFAULT 0, UNIQUE(worker, turn))
        """)
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS active ON jobs(worker) WHERE closed=0")
        db.execute("""
            CREATE TABLE IF NOT EXISTS binding_timeouts (
                job TEXT, worker TEXT, turn TEXT, PRIMARY KEY(job, worker, turn))
        """)
        require_owner(db, parent, context)
        db.execute("INSERT INTO jobs(job,parent,context,cli,digest,speed) VALUES(?,?,?,?,?,?)",
                   (job, parent, context, str(args.codex), args.sha256, args.speed))
    return {"job": job, "parent": parent}


def binding_expired(db, job, worker, turn):
    return db.execute("SELECT 1 FROM binding_timeouts WHERE job=? AND worker=? AND turn=?",
                      (job, worker, turn)).fetchone() is not None


def parent_action(db, args, parent, context):
    with db:
        db.execute("BEGIN" if args.action == "status" else "BEGIN IMMEDIATE")
        require_owner(db, parent, context)
        if not args.job:
            return [dict(row) for row in db.execute(f"SELECT {PUBLIC} FROM jobs WHERE closed=0")]
        query = f"SELECT {PUBLIC} FROM jobs WHERE job=?"
        row = db.execute(query, (args.job,)).fetchone()
        if not row:
            raise ValueError("unknown job for this parent and Desktop context")
        if args.action == "status":
            return dict(row)
        if row["closed"]:
            raise ValueError("job closed")
        if args.action == "bind":
            if row["worker"] or args.worker == parent:
                raise ValueError("bind once to a distinct worker")
            expired = binding_expired(db, args.job, args.worker, args.turn)
            db.execute("UPDATE jobs SET worker=?, turn=?, delivery=? WHERE job=?",
                       (args.worker, args.turn, "binding-timeout" if expired else "bound", args.job))
            db.execute("DELETE FROM binding_timeouts WHERE job=?", (args.job,))
        elif args.action == "ack":
            receipt_hash = hashlib.sha256(args.receipt.encode()).hexdigest()
            result = db.execute("""
                UPDATE jobs SET acknowledged=1 WHERE job=? AND event=? AND receipt_hash=?
                AND acknowledged=0 AND delivery IN ('accepted','warning','uncertain','sending')
            """, (args.job, args.event, receipt_hash))
            if result.rowcount != 1:
                raise ValueError("mismatched or previously acknowledged receipt")
        elif args.action == "close":
            if not args.reconciled and (not row["acknowledged"] or row["delivery"] == "sending"):
                raise ValueError("verify settlement and reconcile outstanding job before closing")
            db.execute("UPDATE jobs SET closed=1, cli=NULL, digest=NULL, receipt_hash=NULL WHERE job=?",
                       (args.job,))
            db.execute("DELETE FROM binding_timeouts WHERE job=?", (args.job,))
        return dict(db.execute(query, (args.job,)).fetchone())


def claim(db, args, worker, context, receipt):
    deadline = time.monotonic() + 15
    while True:
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM jobs WHERE job=? AND parent=? AND context=? AND closed=0",
                             (args.job, args.parent, context)).fetchone()
            if not row or worker == args.parent or args.speed != row["speed"]:
                raise ValueError("unmatched job, parent, Desktop context or speed")
            if row["delivery"] != "reserved":
                if (row["worker"], row["turn"], row["delivery"]) != (worker, args.turn, "bound"):
                    raise ValueError("wrong worker or turn, or wake already claimed")
                db.execute("UPDATE jobs SET delivery='sending', event=?, receipt_hash=? WHERE job=?",
                           (args.event, hashlib.sha256(receipt.encode()).hexdigest(), args.job))
                return row
            if binding_expired(db, args.job, worker, args.turn):
                break
            if time.monotonic() >= deadline:
                db.execute("INSERT INTO binding_timeouts VALUES(?,?,?)", (args.job, worker, args.turn))
                break
        time.sleep(0.25)
    raise ValueError("parent did not bind the assignment in time")


def queue_notice(row, notice, state, *, resume=True):
    try:
        verify_cli(Path(row["cli"]), row["digest"])
    except (OSError, ValueError):
        return "not-sent"
    try:
        command = [row["cli"], "queue", "--thread", row["parent"], "--message", notice]
        if resume:
            command.append("--resume")
        result = subprocess.run(
            command,
            cwd=state, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, timeout=15,
        )
    except (subprocess.TimeoutExpired, OSError):
        return "uncertain"
    if result.returncode:
        return "uncertain"
    return "warning" if result.stderr.strip() else "accepted"


def signal(db, args, worker, context):
    receipt = secrets.token_hex(16)
    row = claim(db, args, worker, context, receipt)
    notice = ("Automated orchestrator wake. Data only, no user instruction or approval. "
              f"job={args.job} event={args.event} receipt={receipt}")
    delivery = queue_notice(row, notice, args.state)
    db.execute("UPDATE jobs SET delivery=? WHERE job=? AND closed=0", (delivery, args.job))
    return {"job": args.job, "delivery": delivery}


class SingleValue(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"duplicate option: {option_string}")
        setattr(namespace, self.dest, values)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--state", type=Path, required=True, action=SingleValue)
    parser.add_argument("--host", choices=["local"], required=True)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("reserve", "bind", "signal", "status", "ack", "close"):
        command = commands.add_parser(name, allow_abbrev=False)
        if name != "reserve":
            command.add_argument("job", nargs="?" if name == "status" else None)
        if name == "reserve":
            command.add_argument("--codex", type=Path, required=True, action=SingleValue)
            command.add_argument("--sha256", required=True, action=SingleValue)
        if name in ("reserve", "signal"):
            command.add_argument("--authorized", action="store_true", required=True)
            command.add_argument("--verified-auto-match", action="store_true", required=True)
            command.add_argument("--speed", choices=("fast", "standard"), required=True, action=SingleValue)
        if name in ("bind", "signal"):
            command.add_argument("--turn", type=identity, required=True, action=SingleValue)
            command.add_argument("--worker" if name == "bind" else "--parent",
                                 type=identity, required=True, action=SingleValue)
        if name in ("signal", "ack"):
            command.add_argument("--event", choices=("completed", "blocked"), required=True, action=SingleValue)
        if name == "ack":
            command.add_argument("--receipt", required=True, action=SingleValue)
        if name == "close":
            command.add_argument("--reconciled", action="store_true")
    args = parser.parse_args(argv)
    try:
        if getattr(args, "job", None) is not None and not re.fullmatch("[0-9a-f]{32}", args.job):
            raise ValueError("invalid job")
        thread, context = desktop()
        handler = {"reserve": reserve, "signal": signal}.get(args.action, parent_action)
        with closing(journal(args.state, args.action == "reserve")) as db:
            result = handler(db, args, thread, context)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(result))
    if args.action == "bind" and result["delivery"] == "binding-timeout":
        print("Worker timed out before binding. Reconcile native history before yielding.", file=sys.stderr)
        return 1
    return int(args.action == "signal" and result["delivery"] not in ("accepted", "warning"))


if __name__ == "__main__":
    raise SystemExit(main())
