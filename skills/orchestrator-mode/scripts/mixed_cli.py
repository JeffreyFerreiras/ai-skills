"""Run a Claude Code, Codex or Cursor Agent CLI worker from a shared inbox.

Uses the same inbox layout and RESUME line as codex_listener.py.
"""

from __future__ import annotations

import argparse
import re

from codex_listener import (
    add_common_arguments, codex_command, job_paths, resume_line, run_job,
)
from codex_permissions import claude_args, cursor_args


def claude_command(executable: str, model: str | None, level: str, parent: str,
                   session: str | None, effort: str | None = None) -> list[str]:
    """Build a non-interactive Claude Code command that reads the brief from stdin."""
    command = [executable, "-p", "--output-format", "stream-json", "--verbose",
               *claude_args(level, parent)]
    if model:
        command += ["--model", model]
    if effort:
        command += ["--effort", effort]
    if session:
        command += ["--resume", session]
    return command


def cursor_command(executable: str, model: str | None, level: str, parent: str,
                   session: str | None, effort: str | None = None) -> list[str]:
    """Use an explicit Cursor model variant and read the brief from stdin."""
    if not model or model.lower() in {"auto", "default"} or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", model):
        raise ValueError("Cursor requires an explicit model ID")
    if effort not in (None, "default"):
        raise ValueError("select effort in the exact Cursor model ID, not via --effort")
    command = [executable, "--print", *cursor_args(level, parent), "--output-format", "stream-json",
               "--model", model]
    if session:
        command += ["--resume", session]
    return command


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker", choices=("claude", "codex", "cursor"), help="worker client")
    add_common_arguments(parser)
    parser.add_argument("--executable", help="worker executable; defaults to claude, codex or cursor-agent")
    args = parser.parse_args(argv)
    executable = args.executable or ("cursor-agent" if args.worker == "cursor" else args.worker)
    if args.worker == "cursor":
        try:
            command = cursor_command(executable, args.model, args.level, args.parent_level, args.session, args.effort)
        except ValueError as exc:
            parser.error(str(exc))
    elif args.worker == "claude":
        command = claude_command(executable, args.model, args.level, args.parent_level, args.session, args.effort)
    else:
        command = codex_command(executable, args.cwd, args.model, args.effort,
                                args.level, args.parent_level, args.session)
    paths = job_paths(args.inbox, args.job)
    summary = run_job(command, paths, args.cwd, args.session, client=args.worker)
    print(resume_line(args.job, summary, paths["report"]), flush=True)
    return 0 if summary.status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
