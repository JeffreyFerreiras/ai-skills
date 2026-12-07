"""Run candidate code with no access to the grader, its credentials, or the network."""

import os
import shutil
import subprocess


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
        "--dev", "/dev", "--proc", "/proc", "--size", "16777216", "--tmpfs", "/tmp",
        "--size", "2097152", "--tmpfs", "/streams",
        bind, convert(fixture), "/work", "--chdir", "/work",
        "--ro-bind", convert(entry), "/work/" + entry.relative_to(fixture).as_posix(),
        "/bin/sh", "-c",
        '/usr/bin/prlimit --as=536870912 --cpu=8 --fsize=1048576 --nproc=128 --nofile=64 -- '
        '/usr/bin/timeout --kill-after=2 12 "$@" >/streams/out 2>/streams/err; status=$?; '
        '/usr/bin/cat /streams/out; /usr/bin/cat /streams/err >&2; exit "$status"',
        "probe", "/usr/bin/python3", "-IB",
        "/work/" + entry.relative_to(fixture).as_posix(), *arguments,
    ])
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                            encoding="utf-8", errors="replace", timeout=24)
    if result.stderr.startswith(("bwrap:", "<3>WSL")):
        raise RuntimeError(result.stderr.strip())
    return result
