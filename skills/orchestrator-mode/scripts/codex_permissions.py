"""Map declared permission levels to worker CLI modes."""

from __future__ import annotations

import argparse

LEVELS = ("read-only", "workspace-write")

CLAUDE_MODES = {"read-only": "plan", "workspace-write": "acceptEdits"}


def check_level(level: str, parent: str) -> str:
    """Return the level when it is known and no broader than the parent's level."""
    for value in (level, parent):
        if value not in LEVELS:
            raise ValueError(f"unknown permission level {value!r}; expected one of {LEVELS}")
    if LEVELS.index(level) > LEVELS.index(parent):
        raise ValueError(f"worker level {level!r} is broader than parent level {parent!r}")
    return level


def codex_args(level: str, parent: str) -> list[str]:
    """Return Codex CLI sandbox flags for the worker."""
    return ["--sandbox", check_level(level, parent)]


def claude_args(level: str, parent: str) -> list[str]:
    """Return Claude Code permission flags for the worker."""
    return ["--permission-mode", CLAUDE_MODES[check_level(level, parent)]]


def cursor_args(level: str, parent: str) -> list[str]:
    """Restrict Cursor Agent CLI assignments to Ask mode."""
    if check_level(level, parent) != "read-only":
        raise ValueError("Cursor CLI requires read-only; use a native chat for writes")
    return ["--mode=ask"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    clients = {"codex": codex_args, "claude": claude_args, "cursor": cursor_args}
    parser.add_argument("client", choices=clients)
    parser.add_argument("level", choices=LEVELS)
    parser.add_argument("--parent", choices=LEVELS, required=True)
    args = parser.parse_args(argv)
    build = clients[args.client]
    print(" ".join(build(args.level, args.parent)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
