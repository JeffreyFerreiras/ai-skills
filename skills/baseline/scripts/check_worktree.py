"""Check local worktree evidence before cleanup of an already verified merge."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess


def git(repo, *args):
    return subprocess.run(["git", "--no-optional-locks", "-C", str(repo), *args], check=True, capture_output=True).stdout


def git_path(repo, option):
    return Path(os.fsdecode(git(repo, "rev-parse", "--path-format=absolute", option).rstrip(b"\r\n"))).resolve()


def check(repo, branch, merged_head, expected_path=None):
    if not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", merged_head):
        raise ValueError("Supply the full task head recorded for the merge")
    ref = "refs/heads/" + branch
    git(repo, "check-ref-format", ref)
    local = git(repo, "for-each-ref", "--format=%(refname) %(objectname)", "--", ref)
    for line in local.decode().splitlines():
        name, tip = line.split(" ", 1)
        if name == ref and tip != merged_head.lower():
            return "local branch has a different head"

    entries = []
    for block in git(repo, "worktree", "list", "--porcelain", "-z").rstrip(b"\0").split(b"\0\0"):
        fields = {}
        for field in block.split(b"\0"):
            key, _, value = field.partition(b" ")
            fields[key] = os.fsdecode(value)
        entries.append(fields)
    matches = [entry for entry in entries if entry.get(b"branch") == ref]
    if not matches:
        if expected_path is not None and (os.path.lexists(expected_path) or any(
            Path(e[b"worktree"]).resolve() == expected_path.resolve() for e in entries
        )):
            return "expected worktree exists or is registered to another checkout"
        return None
    if len(matches) != 1 or expected_path is None:
        return "verify the expected path for the registered task worktree"
    entry = matches[0]
    if entry is entries[0] or b"locked" in entry or b"prunable" in entry:
        return "primary, locked or prunable worktree"
    path = Path(entry[b"worktree"]).resolve()
    if path != expected_path.resolve() or not path.is_dir() or entry.get(b"HEAD") != merged_head.lower():
        return "registered path or worktree head differs from merge evidence"
    if (git_path(path, "--show-toplevel") != path or git_path(path, "--git-common-dir") != git_path(repo, "--git-common-dir")
            or git(path, "symbolic-ref", "--quiet", "HEAD").decode().strip() != ref
            or git(path, "rev-parse", "HEAD").decode().strip() != merged_head.lower()):
        return "checkout at the expected path differs from the registered task worktree"
    if git(path, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignored", "--ignore-submodules=none"):
        return "worktree contains modified, untracked or ignored files"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--merged-head", required=True, help="Recorded task head, including for squash merges")
    parser.add_argument("--worktree", type=Path, help="Expected task worktree path, if one was created")
    args = parser.parse_args()
    try:
        reason = check(args.repo, args.branch, args.merged_head, args.worktree)
    except subprocess.CalledProcessError as error:
        reason = error.stderr.decode(errors="replace").strip() or "Git inspection failed"
    except (OSError, ValueError, RuntimeError) as error:
        reason = str(error)
    print(json.dumps({"local_cleanup_ready": reason is None, "reason": reason}))
    return int(reason is not None)


if __name__ == "__main__":
    raise SystemExit(main())
