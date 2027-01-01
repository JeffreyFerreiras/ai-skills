"""Run one Codex CLI worker from a brief in the shared inbox and announce its result.

The parent starts this in the background. When the worker exits, the report,
event log and status sit beside the brief and the last stdout line is the
RESUME event the parent waits for.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from cli_events import Summary, apply_event, finish, parse_lines
from codex_permissions import LEVELS, codex_args


def identifier(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", value):
        raise ValueError("expected a simple job or session identifier")
    return value


def job_paths(inbox: Path, job: str) -> dict[str, Path]:
    """Return the inbox files that belong to one job."""
    identifier(job)
    inbox = inbox.resolve(strict=True)
    reserved = re.fullmatch(r"CON|PRN|AUX|NUL|(?:COM|LPT)[0-9]", job, re.IGNORECASE)
    if any(c in str(inbox) for c in "\r\n") or (os.name == "nt" and reserved):
        raise ValueError("invalid inbox path or reserved job name")
    return {
        "brief": inbox / f"{job}.brief.md",
        "events": inbox / f"{job}.events.jsonl",
        "stderr": inbox / f"{job}.stderr.txt",
        "report": inbox / f"{job}.report.md",
        "status": inbox / f"{job}.status.json",
    }


def codex_command(executable: str, cwd: Path, model: str | None, effort: str | None,
                  level: str, parent: str, session: str | None) -> list[str]:
    """Build a non-interactive Codex command that reads the brief from stdin."""
    command = [executable, "exec", "--json", "--cd", str(cwd), *codex_args(level, parent)]
    if model:
        command += ["--model", model]
    if effort:
        command += ["-c", f"model_reasoning_effort={effort}"]
    if session:
        command += ["resume", identifier(session)]
    return command + ["-"]


def emit_receipt(job: str, summary: Summary, report: Path) -> int:
    """Write one UTF-8 receipt even when Windows redirects stdout to a pipe."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(f"RESUME {job} status={summary.status} session={summary.session_id or '-'} report={report}", flush=True)
    return 0 if summary.status == "completed" else 1


def run_job(command: list[str], paths: dict[str, Path], cwd: Path, session: str | None = None,
            *, client: str = "codex") -> Summary:
    """Run the worker, stream its events to disk and write the report and status."""
    if paths["brief"].is_symlink() or not paths["brief"].read_text(encoding="utf-8").strip():
        raise ValueError("expected a nonempty inbox brief, not a link")
    for key, path in paths.items():
        if key != "brief" and (path.exists() or path.is_symlink()):
            raise FileExistsError(f"job output already exists: {path}")
    resolved = shutil.which(command[0]) or command[0]
    argv = [resolved, *command[1:]]
    if os.name == "nt" and Path(resolved).suffix.lower() in (".cmd", ".bat"):
        if any(re.search(r'[&|<>^%!"\r\n()]', arg) for arg in argv):
            raise ValueError("use a native worker executable for paths or arguments with shell metacharacters")
    summary = Summary()
    with (paths["events"].open("xb") as log,
          paths["brief"].open("rb") as brief, paths["stderr"].open("xb") as errors):
        try:
            with subprocess.Popen(
                argv, cwd=cwd, stdin=brief, stdout=subprocess.PIPE, stderr=errors,
            ) as process:
                for raw in process.stdout:
                    log.write(raw)
                    log.flush()
                    try:
                        line = raw.decode("utf-8")
                    except UnicodeDecodeError:
                        summary.fail("worker emitted invalid UTF-8")
                        continue
                    for event in parse_lines([line]):
                        apply_event(summary, event, client=client)
            finish(summary, process.returncode, session)
        except OSError as exc:
            summary.fail(str(exc))
    report = summary.final_message or "No final report."
    if summary.status == "failed":
        report = "Worker failed: " + "; ".join(summary.errors) + "\n\n" + report
    try:
        with paths["report"].open("x", encoding="utf-8", newline="\n") as output:
            output.write(report.rstrip() + "\n")
    except (OSError, UnicodeError) as exc:
        summary.fail(f"unable to save report: {exc}")
    with paths["status"].open("x", encoding="utf-8", newline="\n") as output:
        output.write(json.dumps(asdict(summary), indent=2) + "\n")
    return summary


class VerifiedSetting(argparse.Action):
    """Reject contradictory preflight declarations instead of using the last value."""

    def __call__(self, parser, namespace, values, option_string=None):
        previous = getattr(namespace, self.dest, None)
        if previous is not None and previous != values:
            parser.error(f"conflicting values for {option_string}")
        setattr(namespace, self.dest, values)


def parse_job(parser: argparse.ArgumentParser, argv: list[str] | None) -> argparse.Namespace:
    """Check the caller's preflight declarations for a new or resumed worker."""
    parser.add_argument("job", type=identifier, help="job name; the brief is <inbox>/<job>.brief.md")
    parser.add_argument("--inbox", type=Path, required=True)
    parser.add_argument("--cwd", type=lambda value: Path(value).resolve(), default=Path.cwd())
    parser.add_argument("--model")
    parser.add_argument("--effort", type=identifier)
    parser.add_argument("--level", choices=LEVELS, required=True, action=VerifiedSetting)
    parser.add_argument("--parent-level", choices=LEVELS, required=True, action=VerifiedSetting)
    parser.add_argument("--parent-approval", choices=("auto",), required=True)
    parser.add_argument("--verified-worker-approval", choices=("auto",), required=True,
                        help="confirmed effective approval for this invocation, not a worker flag")
    speeds = ("fast", "standard")
    parser.add_argument("--parent-speed", choices=speeds, required=True, action=VerifiedSetting)
    parser.add_argument("--verified-worker-speed", choices=speeds, required=True, action=VerifiedSetting,
                        help="confirmed effective response speed, not a worker flag")
    parser.add_argument("--resume", type=identifier, dest="session", help="session ID to continue")
    args = parser.parse_args(argv)
    if args.parent_speed != args.verified_worker_speed:
        parser.error("verified worker speed must match parent speed")
    return args


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--codex", default="codex", help="Codex executable")
    args = parse_job(parser, argv)
    try:
        command = codex_command(args.codex, args.cwd, args.model, args.effort,
                                args.level, args.parent_level, args.session)
    except ValueError as exc:
        parser.error(str(exc))
    paths = job_paths(args.inbox, args.job)
    summary = run_job(command, paths, args.cwd, args.session)
    return emit_receipt(args.job, summary, paths["report"])


if __name__ == "__main__":
    raise SystemExit(main())
