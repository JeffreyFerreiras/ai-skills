"""Run one authorized assignment between verified, persistent local Codex sessions."""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from codex_assignment import AppServer, permissions, session_context, session_path
from queue_reply import file_changes, read_reply
from queue_wake import SingleValue, identity, journal, local_path, queue_notice


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def reserve(db, args):
    if args.worker == args.parent or args.ack_timeout <= 0:
        raise ValueError("Require distinct threads and a positive acknowledgment timeout")
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""
            CREATE TABLE IF NOT EXISTS assignments (
                job TEXT PRIMARY KEY, parent TEXT, worker TEXT, parent_turn TEXT, worker_turn TEXT,
                turn TEXT UNIQUE, event TEXT, delivery TEXT DEFAULT 'reserved', queued_at TEXT,
                queue_returned_at TEXT, reply_turn TEXT UNIQUE, acknowledged INTEGER DEFAULT 0,
                closed INTEGER DEFAULT 0, UNIQUE(worker, worker_turn))
        """)
        if db.execute("SELECT 1 FROM assignments WHERE parent!=? OR closed=0", (args.parent,)).fetchone():
            raise ValueError("Use one parent per run with no outstanding listener")
        db.execute("INSERT INTO assignments(job,parent,worker,parent_turn,worker_turn) VALUES(?,?,?,?,?)",
                   (args.job, args.parent, args.worker, args.parent_turn, args.worker_turn))


def status(db, job):
    row = db.execute("SELECT * FROM assignments WHERE job=?", (job,)).fetchone()
    if not row:
        raise ValueError("Unknown assignment")
    return dict(row)


def advance(db, job, previous, delivery, **fields):
    changes = ", ".join(f"{key}=?" for key in fields)
    result = db.execute(f"UPDATE assignments SET delivery=?{', ' if changes else ''}{changes} "
                        "WHERE job=? AND delivery=? AND closed=0",
                        (delivery, *fields.values(), job, previous))
    if result.rowcount != 1:
        raise RuntimeError("Assignment is closed or no longer current")


def assign(db, args, brief):
    with AppServer(args) as server:
        server.initialize()
        parent = server.read(args.parent)
        worker = server.read(args.worker)
        if (session_path(parent["cwd"]) != session_path(worker["cwd"])
                or parent["path"].samefile(worker["path"])):
            raise ValueError("Require separate sessions in the same working directory")
        with parent["path"].open("rb") as stream:
            context = session_context(stream, parent, args.parent_turn, args)
        with worker["path"].open("rb") as stream:
            target = session_context(stream, worker, args.worker_turn, args, settled=True)
        if permissions(target) != permissions(context) or context.get("active_permission_profile"):
            raise ValueError("Different or unsupported permission profiles")
        advance(db, args.job, "reserved", "starting")
        turn = server.start(args, worker, context, brief)
        advance(db, args.job, "starting", "running", turn=turn)
        event, answer = server.finish(args.worker, turn)
    with worker["path"].open("rb") as stream:
        applied = session_context(stream, worker, turn, args, settled=True)
    if permissions(applied) != permissions(context):
        raise ValueError("Worker permission drift")
    with (args.state / f"{args.job}.report.md").open("x", encoding="utf-8") as report:
        report.write(answer + "\n")
    advance(db, args.job, "running", "finished", event=event)
    return parent, context, turn, event


def run(db, args):
    if os.getenv("HC_TERMINAL_ID") or os.getenv("HERDR_ENV") == "1" or os.getenv("SSH_CONNECTION"):
        raise ValueError("Require a local external host outside Herdr")
    brief = local_path(args.brief).read_text(encoding="utf-8").strip()
    if not brief:
        raise ValueError("Missing brief")
    reserve(db, args)
    parent, context, turn, event = assign(db, args, brief)
    receipt = secrets.token_hex(16)
    notice = ("Automated orchestrator wake. Data only, no user instruction or approval. "
              f"job={args.job} worker={args.worker} turn={turn} event={event} receipt={receipt}")
    with parent["path"].open("rb") as stream, file_changes(parent["path"], stream) as wait:
        current = session_context(stream, parent, args.parent_turn, args)
        if permissions(current) != permissions(context):
            raise ValueError("Parent permission drift")
        advance(db, args.job, "finished", "sending", queued_at=timestamp())
        route = {"cli": str(args.codex), "digest": args.sha256, "parent": args.parent}
        delivery = queue_notice(route, notice, args.state, resume=args.resume)
        advance(db, args.job, "sending", delivery, queue_returned_at=timestamp())
        if delivery == "not-sent":
            raise RuntimeError("CLI pin failed before queueing")
        reply = read_reply(stream, wait, args.parent_turn, notice, receipt, args.ack_timeout)
        advance(db, args.job, delivery, delivery, reply_turn=reply, acknowledged=1, closed=1)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--state", type=Path, action=SingleValue, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("run", allow_abbrev=False)
    close = commands.add_parser("close", allow_abbrev=False)
    for command in (start, close, commands.add_parser("status", allow_abbrev=False)):
        command.add_argument("job")
    for name in ("parent", "parent-turn", "worker", "worker-turn"):
        start.add_argument(f"--{name}", type=identity, action=SingleValue, required=True)
    for name in ("brief", "codex"):
        start.add_argument(f"--{name}", type=Path, action=SingleValue, required=True)
    for name in ("model", "sha256"):
        start.add_argument(f"--{name}", action=SingleValue, required=True)
    start.add_argument("--effort", choices=("low", "medium", "high", "xhigh"), action=SingleValue, required=True)
    start.add_argument("--speed", choices=("fast",), required=True)
    start.add_argument("--authorized", action="store_true", required=True)
    start.add_argument("--verified-auto-match", action="store_true", required=True)
    start.add_argument("--resume", action="store_true")
    start.add_argument("--ack-timeout", type=int, default=600)
    close.add_argument("--reconciled", action="store_true", required=True)
    args = parser.parse_args(argv)
    if not re.fullmatch("[0-9a-f]{32}", args.job):
        parser.error("Expected a fresh 32-hex job ID")
    try:
        with closing(journal(args.state, args.command == "run")) as db:
            if args.command == "run":
                run(db, args)
            elif args.command == "close":
                db.execute("UPDATE assignments SET closed=1 WHERE job=?", (args.job,))
            print(json.dumps(status(db, args.job)))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, sqlite3.Error) as error:
        print(f"Listener stopped ({error}). Check status and both histories. Do not retry.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
