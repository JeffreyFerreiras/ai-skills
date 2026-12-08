"""Check local worktree evidence before cleanup of an already verified merge."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory


def git(repo, *args, env=None, input_data=None):
    # Cleanup needs current filesystem evidence even if a monitor missed an event.
    command = ["git", "--no-optional-locks", "-C", str(repo), "-c", "core.fsmonitor=false",
               "-c", "core.untrackedCache=false", *args]
    return subprocess.run(command, check=True, capture_output=True, env=env, input=input_data).stdout


def git_path(repo, option):
    return Path(os.fsdecode(git(repo, "rev-parse", "--path-format=absolute", option).removesuffix(b"\n"))).resolve()


def sparse_omissions(path, head, missing):
    try:
        included = git(path, "sparse-checkout", "check-rules", "-z", input_data=b"\0".join(missing) + b"\0")
        return set(missing) - set(included.split(b"\0"))
    except subprocess.CalledProcessError:
        # Git before 2.41 can apply the same rules to a disposable checkout and index.
        with TemporaryDirectory(prefix="baseline-sparse-") as directory:
            scratch = Path(directory)
            checkout = scratch / "worktree"
            checkout.mkdir()
            env = {**os.environ, "GIT_INDEX_FILE": str(scratch / "index")}
            config = ["--work-tree=" + str(checkout), "-c", "core.splitIndex=false", "-c", "index.sparse=false"]
            keys = git(path, "config", "--null", "--name-only", "--list").split(b"\0")
            for key in keys:
                if key.startswith(b"filter.") and key.rsplit(b".", 1)[-1] in (b"process", b"smudge", b"required"):
                    config.extend(["-c", os.fsdecode(key) + ("=false" if key.endswith(b".required") else "=")])
            git(path, *config, "read-tree", "-mu", head, env=env)
            entries = git(path, *config, "ls-files", "-t", "-z", env=env).split(b"\0")
            return set(missing) & {entry[2:] for entry in entries if entry.startswith(b"S ")}


def masked_changes(path, head):
    # Normal status skips these entries even when their worktree bytes have changed.
    entries = git(path, "ls-files", "-v", "-z").split(b"\0")
    masked = [entry for entry in entries if entry[:1].islower() or entry.startswith(b"S ")]
    if not masked:
        return False
    missing = [entry[2:] for entry in masked if entry[:1].upper() == b"S"
               and not os.path.lexists(path / os.fsdecode(entry[2:]))]
    absent_sparse = []
    if missing and git(path, "config", "--type=bool", "--default=false", "--get", "core.sparseCheckout").strip() == b"true":
        absent_sparse = sparse_omissions(path, head, missing)
    with TemporaryDirectory(prefix="baseline-index-") as directory:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(directory) / "index")}
        config = ("-c", "core.splitIndex=false", "-c", "core.sparseCheckout=false", "-c", "index.sparse=false",
                  "-c", "core.ignoreStat=false")
        git(path, *config, "read-tree", head, env=env)
        if absent_sparse:
            git(path, *config, "update-index", "--skip-worktree", "-z", "--stdin",
                input_data=b"\0".join(absent_sparse) + b"\0", env=env)
        return bool(git(path, *config, "status", "--porcelain=v1", "-z", "--untracked-files=no",
                        "--ignore-submodules=none", env=env))


def check(repo, branch, merged_head, expected_path=None, require_removed=False):
    if not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", merged_head):
        raise ValueError("Supply the full task head recorded for the merge")
    ref = "refs/heads/" + branch
    git(repo, "check-ref-format", ref)
    local = git(repo, "for-each-ref", "--format=%(refname) %(objectname)", "--", ref)
    for line in local.split(b"\n"):
        name, _, tip = line.partition(b" ")
        if name == os.fsencode(ref) and tip != merged_head.lower().encode("ascii"):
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
    if require_removed:
        return "task worktree is still registered; retain both refs"
    if len(matches) != 1 or expected_path is None:
        return "verify the expected path for the registered task worktree"
    entry = matches[0]
    if entry is entries[0] or b"locked" in entry or b"prunable" in entry:
        return "primary, locked or prunable worktree"
    path = Path(entry[b"worktree"]).resolve()
    if path != expected_path.resolve() or not path.is_dir() or entry.get(b"HEAD") != merged_head.lower():
        return "registered path or worktree head differs from merge evidence"
    if (git_path(path, "--show-toplevel") != path or git_path(path, "--git-common-dir") != git_path(repo, "--git-common-dir")
            or os.fsdecode(git(path, "symbolic-ref", "--quiet", "HEAD").removesuffix(b"\n")) != ref
            or git(path, "rev-parse", "HEAD").decode().strip() != merged_head.lower()):
        return "checkout at the expected path differs from the registered task worktree"
    if git(path, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignored", "--ignore-submodules=none"):
        return "worktree contains modified, untracked or ignored files"
    if masked_changes(path, merged_head):
        return "worktree contains tracked changes hidden by index flags"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--merged-head", required=True, help="Recorded task head, including for squash merges")
    parser.add_argument("--worktree", type=Path, help="Expected task worktree path, if one was created")
    parser.add_argument("--require-removed", action="store_true", help="Require absence before deleting branch refs")
    args = parser.parse_args()
    try:
        reason = check(args.repo, args.branch, args.merged_head, args.worktree, args.require_removed)
    except subprocess.CalledProcessError as error:
        reason = error.stderr.decode(errors="replace").strip() or "Git inspection failed"
    except (OSError, ValueError, RuntimeError) as error:
        reason = str(error)
    print(json.dumps({"local_cleanup_ready": reason is None, "reason": reason}))
    return int(reason is not None)


if __name__ == "__main__":
    raise SystemExit(main())
