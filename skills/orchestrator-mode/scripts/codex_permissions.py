"""Select worker flags after checking declared permission levels."""

from __future__ import annotations

import argparse

LEVELS = ("read-only", "workspace-write")


def check_level(level: str, parent: str) -> str:
    """Require the same supported permission level for parent and worker."""
    for value in (level, parent):
        if value not in LEVELS:
            raise ValueError(f"unknown permission level {value!r}; expected one of {LEVELS}")
    if level != parent:
        raise ValueError(f"worker level {level!r} must match parent level {parent!r}")
    return level


def codex_args(level: str, parent: str) -> list[str]:
    """Automatic review selects workspace-write. Read-only needs independent Auto enforcement."""
    if check_level(level, parent) == "workspace-write":
        return ["--approve-for-me"]
    return ["--sandbox", "read-only"]


def claude_args(level: str, parent: str) -> list[str]:
    """Use Auto with independently enforced filesystem limits."""
    check_level(level, parent)
    return ["--permission-mode", "auto"]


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
