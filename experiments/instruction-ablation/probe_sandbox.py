"""Run candidate code with no access to the grader, its credentials, or the network."""

import os
from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).resolve().parent


def wsl_path(path):
    return subprocess.check_output(
        ["wsl", "-d", "Ubuntu", "--exec", "wslpath", "-a", str(path)],
        encoding="utf-8",
    ).strip()


def execute(fixture, entry, arguments, *, writable=False):
    if os.name == "nt":
        bwrap = os.environ.get("AI_SKILLS_EVAL_WSL_BWRAP", "/usr/bin/bwrap")
        command = ["wsl", "-d", "Ubuntu", "--cd", "/tmp", "--exec", bwrap]
        convert = wsl_path
    else:
        binary = shutil.which("bwrap")
        if binary is None:
            raise RuntimeError("Bubblewrap is required to grade model-generated Python")
        command = [binary]
        convert = str

    bind = "--bind" if writable else "--ro-bind"
    command.extend([
        "--unshare-all", "--die-with-parent", "--clearenv", "--setenv", "LC_ALL", "C.UTF-8",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin",
        "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
        bind, convert(fixture), "/work", "--chdir", "/work",
        "--ro-bind", convert(entry), "/work/" + entry.relative_to(fixture).as_posix(),
        "/usr/bin/timeout", "12", "/usr/bin/python3", "-IB",
        "/work/" + entry.relative_to(fixture).as_posix(), *arguments,
    ])
    result = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace", timeout=24)
    if result.stderr.startswith(("bwrap:", "<3>WSL")):
        raise RuntimeError(result.stderr.strip())
    return result
