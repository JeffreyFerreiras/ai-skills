"""Shared fixtures: script imports and a fake worker executable that replays events."""

from __future__ import annotations

import os
import stat
import sys
import textwrap
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))


def verified_settings(level: str, speed: str) -> list[str]:
    return ["--parent-level", level, "--level", level,
            "--parent-approval", "auto", "--verified-worker-approval", "auto",
            "--parent-speed", speed, "--verified-worker-speed", speed]


def fake_worker(folder: Path, events: list[str], exit_code: int = 0) -> Path:
    """Create an executable that records its argv and stdin, then prints events."""
    body = folder / "fake_worker.py"
    body.write_text(textwrap.dedent(f"""
        import json, sys
        from pathlib import Path
        Path({str(folder / 'call.json')!r}).write_text(
            json.dumps({{"argv": sys.argv[1:], "stdin": sys.stdin.read()}}), encoding="utf-8")
        for line in {events!r}:
            print(line)
        sys.exit({exit_code})
    """), encoding="utf-8")
    if os.name == "nt":
        launcher = folder / "worker.cmd"
        launcher.write_text(f'@"{sys.executable}" "{body}" %*\r\n', encoding="utf-8")
    else:
        launcher = folder / "worker"
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{body}" "$@"\n', encoding="utf-8")
        launcher.chmod(launcher.stat().st_mode | stat.S_IEXEC)
    return launcher
