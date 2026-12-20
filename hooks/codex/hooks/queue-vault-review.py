"""Queue session IDs for the scheduled Codex vault review."""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


REVIEW_THREAD_ID = "<REVIEW_THREAD_ID>"
QUEUE_DIR = Path(__file__).resolve().parent.parent / "vault-review-queue"


def queue_session(event: dict, queue_dir: Path) -> None:
    if event.get("hook_event_name") != "SessionEnd":
        return

    session_id = event.get("session_id")
    if not isinstance(session_id, str) or not session_id or session_id == REVIEW_THREAD_ID:
        return

    entry = {
        "session_id": session_id,
        "queued_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    queue_dir.mkdir(parents=True, exist_ok=True)
    # A new file for every event lets the reviewer clear its snapshot while hooks keep running.
    marker = queue_dir / f"{uuid4().hex}.json"
    staging = marker.with_suffix(".tmp")
    with staging.open("x", encoding="utf-8") as stream:
        json.dump(entry, stream)
        stream.write("\n")
    staging.replace(marker)


if __name__ == "__main__":
    queue_session(json.load(sys.stdin.buffer), QUEUE_DIR)
