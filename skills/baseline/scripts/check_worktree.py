"""Inspect a merged task worktree and optionally run guarded, non-force removal."""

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
               "-c", "core.untrackedCache=false", "-c", "core.hooksPath=/dev/null", *args]
    redirected = {"GIT_CONFIG", "GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                  "GIT_NAMESPACE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"}
    environment = {k: v for k, v in os.environ.items() if k.upper() not in redirected}
    environment.update(BASELINE_NO_FILTER="", BASELINE_FILTER_OPTIONAL="false")
    environment.update(env or {})
    return subprocess.run(command, check=True, capture_output=True, env=environment, input=input_data).stdout


def git_path(repo, option):
    return Path(os.fsdecode(git(repo, "rev-parse", "--path-format=absolute", option).removesuffix(b"\n"))).resolve()


def external_filter_overrides(path):
    config = []
    keys = git(path, "config", "--includes", "--null", "--name-only", "--list").split(b"\0")
    for key in sorted(set(keys)):
        if key.startswith(b"filter.") and key.rsplit(b".", 1)[-1] in (b"clean", b"process", b"smudge", b"required"):
            variable = "BASELINE_FILTER_OPTIONAL" if key.endswith(b".required") else "BASELINE_NO_FILTER"
            config.append(f"--config-env={os.fsdecode(key)}={variable}")
    return config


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
            env = {"GIT_INDEX_FILE": str(scratch / "index")}
            config = ["--work-tree=" + str(checkout), "-c", "core.splitIndex=false", "-c", "index.sparse=false"]
            config.extend(external_filter_overrides(path))
            git(path, *config, "read-tree", "-mu", head, env=env)
            entries = git(path, *config, "ls-files", "-t", "-z", env=env).split(b"\0")
            return set(missing) & {entry[2:] for entry in entries if entry.startswith(b"S ")}


def tracked_changes(path, head, filter_config):
    absent_sparse = set()
    if git(path, "config", "--type=bool", "--default=false", "--get", "core.sparseCheckout").strip() == b"true":
        entries = git(path, "ls-files", "-t", "-z").split(b"\0")
        missing = [entry[2:] for entry in entries if entry.startswith(b"S ")
                   and not os.path.lexists(path / os.fsdecode(entry[2:]))]
        if missing:
            absent_sparse = sparse_omissions(path, head, missing)
    # An index built from HEAD has neither cached worktree timestamps nor user-set validity flags.
    with TemporaryDirectory(prefix="baseline-index-") as directory:
        env = {"GIT_INDEX_FILE": str(Path(directory) / "index")}
        config = (*filter_config, "-c", "core.splitIndex=false", "-c", "core.sparseCheckout=false", "-c", "index.sparse=false",
                  "-c", "core.ignoreStat=false")
        git(path, *config, "read-tree", head, env=env)
        if absent_sparse:
            git(path, *config, "update-index", "--skip-worktree", "-z", "--stdin",
                input_data=b"\0".join(absent_sparse) + b"\0", env=env)
        return bool(git(path, *config, "-c", "core.ignoreCase=false", "status", "--porcelain=v1", "-z", "--untracked-files=no",
                        "--ignore-submodules=none", env=env))


def unreferenced_history(repo, refs, merged_head, administrative=None):
    tips = set(git(repo, "reflog", "show", "--no-show-signature", "--no-patch", "--format=%H", *refs, "--").splitlines())
    if administrative is not None and os.path.lexists(administrative / "ORIG_HEAD"):
        tips.add(git(repo, "rev-parse", "--verify", "ORIG_HEAD^{commit}").strip())
    tips.discard(merged_head.lower().encode("ascii"))
    if not tips:
        return False
    return bool(git(repo, "rev-list", "--max-count=1", "--stdin", "--not", "--all",
                    input_data=b"\n".join(tips) + b"\n"))


def check(repo, branch, merged_head, expected_path=None, require_removed=False, *, remove=False):
    if not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", merged_head):
        raise ValueError("Supply the full task head recorded for the merge")
    if remove and (expected_path is None or require_removed):
        raise ValueError("Removal requires the expected task worktree path")
    ref = "refs/heads/" + branch
    git(repo, "check-ref-format", ref)
    local = git(repo, "for-each-ref", "--format=%(refname) %(objectname)", "--", ref)
    local_exists = False
    for line in local.split(b"\n"):
        name, _, tip = line.partition(b" ")
        if name == os.fsencode(ref):
            local_exists = True
            if tip != merged_head.lower().encode("ascii"):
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
        if local_exists and unreferenced_history(repo, [ref], merged_head):
            return "the task branch reflog retains commits outside all current refs"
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
    # Git refuses ordinary removal of a populated submodule. Avoid invoking its local filters during status.
    for record in git(path, "ls-files", "--stage", "-z").split(b"\0"):
        if record.startswith(b"160000 "):
            submodule = path / os.fsdecode(record.split(b"\t", 1)[1])
            if submodule.is_dir() and any(submodule.iterdir()):
                return "worktree contains a populated submodule"
    administrative = git_path(path, "--absolute-git-dir")
    for name in ("MERGE_HEAD", "MERGE_AUTOSTASH", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-apply",
                 "rebase-merge", "sequencer", "BISECT_START", "index.lock"):
        if os.path.lexists(administrative / name):
            return f"worktree has an unfinished Git operation ({name})"
    # Git removes these private ref namespaces with the worktree administration directory.
    if git(path, "for-each-ref", "--count=1", "--format=%(refname)", "refs/worktree", "refs/bisect", "refs/rewritten"):
        return "worktree has private refs"
    if unreferenced_history(path, ["HEAD", ref], merged_head, administrative):
        return "worktree or branch recovery history retains commits outside all current refs"
    filter_config = external_filter_overrides(path)
    if git(path, *filter_config, "-c", "core.ignoreCase=false", "status", "--porcelain=v1", "-z",
           "--untracked-files=all", "--ignored", "--ignore-submodules=none"):
        return "worktree contains modified, untracked, ignored or externally filtered contents that cannot be verified"
    if tracked_changes(path, merged_head, filter_config):
        return "tracked contents differ from the recorded head when checked without external filters"
    if remove:
        if Path.cwd().resolve().is_relative_to(path) or repo.resolve().is_relative_to(path):
            return "run removal from outside the target worktree"
        git(repo, *filter_config, "worktree", "remove", "--", str(path))
        return check(repo, branch, merged_head, expected_path, require_removed=True)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--merged-head", required=True, help="Recorded task head, including for squash merges")
    parser.add_argument("--worktree", type=Path, help="Expected task worktree path, if one was created")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--require-removed", action="store_true", help="Require absence before deleting branch refs")
    mode.add_argument("--remove-worktree", action="store_true", help="Remove only a verified clean linked worktree")
    args = parser.parse_args()
    try:
        reason = check(args.repo, args.branch, args.merged_head, args.worktree, args.require_removed, remove=args.remove_worktree)
    except subprocess.CalledProcessError as error:
        reason = error.stderr.decode(errors="replace").strip() or "Git inspection failed"
    except (OSError, ValueError, RuntimeError) as error:
        reason = str(error)
    print(json.dumps({"local_cleanup_ready": reason is None, "reason": reason}))
    return int(reason is not None)


if __name__ == "__main__":
    raise SystemExit(main())
