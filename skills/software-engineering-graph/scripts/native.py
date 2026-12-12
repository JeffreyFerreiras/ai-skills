"""Build the two Rust commands outside the skill and launch from the caller's directory."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = ("graphctl", "helper-register")


def target_dir():
    base = os.environ.get("LOCALAPPDATA" if os.name == "nt" else "XDG_CACHE_HOME")
    cache = Path(base) if base and Path(base).is_absolute() else Path.home() / ".cache"
    identity = hashlib.sha256(os.fsencode(ROOT)).hexdigest()[:20]
    return cache / "software-engineering-graph" / identity


def build():
    command = ["cargo", "build", "--quiet", "--locked", "--release",
               "--message-format=json-render-diagnostics", "--target-dir", str(target_dir())]
    for name in COMMANDS:
        command.extend(["--bin", name])
    try:
        result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE)
    except FileNotFoundError:
        raise SystemExit("Install Rust and Cargo 1.85 or newer to build software-engineering-graph.")
    if result.returncode:
        raise SystemExit(result.returncode)
    binaries = {}
    for line in result.stdout.splitlines():
        record = json.loads(line)
        if record.get("reason") == "compiler-artifact" and record.get("executable"):
            binaries[record["target"]["name"]] = record["executable"]
    if not all(name in binaries for name in COMMANDS):
        raise SystemExit("Cargo did not report both graph executables.")
    return binaries


def launch(name):
    binary = build()[name]
    argv = [binary, *sys.argv[1:]]
    if os.name == "nt":
        # Windows execv loses argument quoting and can exit before the child.
        raise SystemExit(subprocess.run(argv).returncode)
    os.execv(binary, argv)


if __name__ == "__main__":
    for name, path in build().items():
        print(name, path)
