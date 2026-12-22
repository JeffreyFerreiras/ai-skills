"""Summarize JSONL event streams from Codex, Claude Code and Cursor Agent."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Iterator


@dataclass
class Summary:
    """Terminal state recovered from one worker event stream."""

    session_id: str | None = None
    status: str = "running"
    final_message: str | None = None
    errors: list[str] = field(default_factory=list)
    protocol: str | None = None
    startup_session: str | None = None
    candidate_message: str | None = None

    def fail(self, message: str) -> None:
        self.status = "failed"
        self.final_message = None
        self.candidate_message = None
        self.errors.append(message)

    def complete(self, text: object) -> None:
        if not isinstance(text, str) or not text.strip() or re.search(r"[\ud800-\udfff]", text):
            self.fail("missing final message")
            return
        self.final_message = text
        self.candidate_message = None
        self.status = "completed"


def parse_lines(lines: Iterable[str]) -> Iterator[dict]:
    """Yield JSON objects without retaining the full event log."""
    for line in lines:
        text = line.strip()
        if not text:
            continue
        try:
            value = json.loads(text)
        except (ValueError, RecursionError):
            if text.startswith("{"):
                yield {"type": "error", "message": "malformed worker event"}
            continue
        if isinstance(value, dict):
            yield value


def _codex_event(summary: Summary, event: dict) -> None:
    kind = event["type"]
    if kind in ("turn.started", "item.started"):
        summary.candidate_message = None
    elif kind == "item.completed":
        item = event.get("item")
        if not isinstance(item, dict) or not isinstance(item.get("type"), str) or not item["type"].strip():
            summary.fail("malformed completed item")
            return
        summary.candidate_message = None
        if item["type"] == "error":
            summary.fail(str(item.get("message") or "Codex item failed"))
            return
        if item["type"] == "agent_message":
            if item.get("phase") in (None, "final_answer"):
                summary.candidate_message = item.get("text")
    elif kind == "turn.completed":
        summary.complete(summary.candidate_message)


def _stream_result(summary: Summary, event: dict, client: str | None) -> None:
    if not event.get("session_id") or event.get("is_error") is not False or event.get("subtype") != "success":
        summary.fail(str(event.get("result") or "missing or unsuccessful result"))
        return
    if (event.get("terminal_reason", "completed") != "completed"
            or event.get("stop_reason", "end_turn") != "end_turn"
            or event.get("permission_denials", []) != []
            or (client != "cursor" and not {"stop_reason", "permission_denials"} <= event.keys())):
        summary.fail("incomplete, refused or permission-denied result")
        return
    summary.complete(event.get("result"))


def apply_event(summary: Summary, event: dict, *, client: str | None = None) -> None:
    """Fold one worker event into the summary."""
    kind = event.get("type")
    if summary.status == "failed":
        return
    if summary.status == "completed":
        summary.fail("unexpected event after terminal result")
        return
    if kind in ("error", "turn.failed"):
        summary.fail(_message(event.get("error", event)))
        return
    if not isinstance(kind, str) or not kind.strip():
        summary.fail("missing event type")
        return
    if kind == "system" and event.get("subtype") in ("model_refusal_fallback", "model_refusal_no_fallback",
                                                     "permission_denied"):
        summary.fail(str(event["subtype"]))
        return
    init = kind == "system" and event.get("subtype") == "init"
    codex = kind.startswith(("thread.", "turn.", "item."))
    protocol = "codex" if codex else "stream-json"
    expected = "stream-json" if client in ("claude", "cursor") else client
    if (codex or init or kind == "result") and protocol != (summary.protocol or expected or protocol):
        summary.fail("unexpected client protocol")
        return
    if not summary.session_id and kind == "system" and not init:
        startup = event.get("session_id")
        if startup is not None:
            if (not isinstance(startup, str) or not startup or summary.startup_session not in (None, startup)):
                summary.fail("conflicting startup session ID")
                return
            summary.startup_session = startup
        return
    if kind == "thread.started" or init:
        session = event.get("thread_id" if kind == "thread.started" else "session_id")
        if (summary.session_id or summary.startup_session not in (None, session)
                or not isinstance(session, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", session)):
            summary.fail("missing, invalid or duplicate session ID")
            return
        summary.protocol = protocol
        summary.session_id = session
        return
    if any(event.get(key, summary.session_id) != summary.session_id for key in ("session_id", "thread_id")):
        summary.fail("conflicting session ID")
        return
    if not summary.session_id and (codex or kind == "result"):
        summary.fail("missing session start")
        return
    if codex:
        _codex_event(summary, event)
    elif kind == "result":
        _stream_result(summary, event, client)


def summarize(events: Iterable[dict], *, client: str | None = None) -> Summary:
    """Reduce an event sequence to its session, status, final message and errors."""
    summary = Summary()
    for event in events:
        apply_event(summary, event, client=client)
    return summary


def finish(summary: Summary, exit_code: int, expected_session: str | None = None) -> Summary:
    """Settle the status once the worker process has exited."""
    if exit_code != 0:
        summary.fail(f"exit code {exit_code}")
    if summary.status == "running":
        summary.fail("missing terminal event")
    if not summary.session_id or (expected_session and summary.session_id != expected_session):
        summary.fail("missing or unexpected session")
    if summary.status == "failed":
        summary.final_message = None
        summary.candidate_message = None
    return summary


def _message(error: object) -> str:
    if isinstance(error, dict):
        return str(error.get("message") or error)
    return str(error)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("events", type=Path, help="JSONL event file")
    parser.add_argument("--client", choices=("cursor", "codex", "claude"), required=True)
    args = parser.parse_args(argv)
    with args.events.open(encoding="utf-8") as handle:
        summary = summarize(parse_lines(handle), client=args.client)
    json.dump(asdict(summary), sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if summary.status != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
