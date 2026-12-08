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


def git_path(repo, *options):
    return Path(os.fsdecode(git(repo, "rev-parse", "--path-format=absolute", *options).removesuffix(b"\n"))).resolve()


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


def has_reflog(repo, ref):
    try:
        git(repo, "reflog", "exists", ref)
    except subprocess.CalledProcessError as error:
        if error.returncode == 1:
            return False
        raise
    return True


def ref_storage(repo):
    storage = git(repo, "rev-parse", "--show-ref-format").strip()
    if storage == b"--show-ref-format":  # Older Git only had the files backend.
        storage = git(repo, "config", "--local", "--default=files", "--get", "extensions.refStorage").strip()
    return storage


def root_ref_exists(repo, administrative, storage, name):
    if os.path.lexists(administrative / name):
        return True
    if storage == b"files":
        return False
    try:
        git(repo, "show-ref", "--exists", name)
    except subprocess.CalledProcessError as error:
        if error.returncode == 2:  # Other exit codes are lookup failures.
            return False
        raise
    return True


def original_head_commit(repo, storage):
    try:
        oid = git(repo, "show-ref", "--verify", "--hash", "--", "ORIG_HEAD").strip().decode("ascii")
    except subprocess.CalledProcessError:
        if storage != b"files":
            raise
        # Before Git 2.44, show-ref --verify only supported HEAD and refs/ names.
        lookup = ("-c", "core.warnAmbiguousRefs=false", "rev-parse", "--verify")
        matched = git(repo, *lookup, "--symbolic-full-name", "ORIG_HEAD").removesuffix(b"\n")
        if matched != b"ORIG_HEAD" and matched != git(repo, "symbolic-ref", "--quiet", "ORIG_HEAD").removesuffix(b"\n"):
            raise ValueError("ORIG_HEAD resolved through a different ref")
        return git(repo, *lookup, "ORIG_HEAD^{commit}").strip()
    return git(repo, "rev-parse", "--verify", oid + "^{commit}").strip()


def valid_loose_recovery_record(path, administrative, storage):
    if storage != b"files":
        # Reftable writes a compatibility HEAD file. Other loose values are outside the table.
        return path == administrative / "HEAD" and path.is_file() and path.read_bytes() == b"ref: refs/heads/.invalid\n"
    if path.is_file():
        record = path.read_bytes()
        return b"\0" not in record and len(record.removeprefix(b"ref:").split(None, 1)) == 1
    # Git can resolve a dangling filesystem symlink through the common ref store.
    return path.is_symlink() and not path.exists()


def fetch_head_blocker(repo, path, ref, oid_length):
    unverified = f"cannot verify {ref!r} in the worktree's ORIG_HEAD recovery chain"
    if not path.is_file():
        return unverified
    revisions = set()
    oid = re.compile(rb"[0-9a-fA-F]{%d}" % oid_length)
    for line in path.read_bytes().removesuffix(b"\n").split(b"\n"):
        fields = line.split(b"\t", 2)
        if (b"\0" in line or len(fields) != 3 or not oid.fullmatch(fields[0])
                or fields[1] not in (b"", b"not-for-merge")):
            return unverified
        revisions.add(fields[0])
    try:
        unretained = git(repo, "rev-list", "--objects", "--count", "--filter=tree:0", "--max-count=1",
                         "--stdin", "--not", "--all", input_data=b"\n".join(revisions) + b"\n")
    except subprocess.CalledProcessError:
        return unverified
    if unretained.strip() != b"0":
        return f"cannot verify that current refs retain all fetched objects in the worktree's ORIG_HEAD target {ref!r}"
    return None


def recovery_ref_survives(ref, administrative, common, task_ref):
    if ref.startswith("main-worktree/"):
        return True
    qualified = common / ref
    if qualified.is_relative_to(common / "worktrees"):
        return not qualified.is_relative_to(administrative)
    private = ("refs/worktree/", "refs/bisect/", "refs/rewritten/")
    return ref.startswith("refs/") and not ref.startswith(private) and ref != task_ref


def private_recovery_chain_blocker(repo, administrative, storage, oid_length, task_ref):
    common = git_path(repo, "--git-common-dir")
    ref = "ORIG_HEAD"
    seen = set()
    while ref not in seen:
        seen.add(ref)
        unverified = f"cannot verify {ref!r} in the worktree's ORIG_HEAD recovery chain"
        if ref.startswith("main-worktree/"):
            paths = (common / ref.removeprefix("main-worktree/"),)
        else:
            paths = (administrative / ref, common / ref)
        for path in paths:
            if not os.path.lexists(path):
                continue
            if not path.is_relative_to(administrative):
                target = path.resolve()
                if (target.is_relative_to(administrative) or target.is_relative_to(repo)
                        or path.parent.resolve().is_relative_to(administrative)):
                    return f"ORIG_HEAD uses surviving ref {ref!r} whose file would disappear with the worktree"
                continue
            if path == administrative / "FETCH_HEAD":
                blocker = fetch_head_blocker(repo, path, ref, oid_length)
                if blocker:
                    return blocker
            elif not valid_loose_recovery_record(path, administrative, storage):
                return unverified
        try:
            target = git(repo, "symbolic-ref", "--quiet", "--no-recurse", "--", ref)
        except subprocess.CalledProcessError as error:
            return None if error.returncode == 1 else unverified  # A direct ref ends the chain.
        next_ref = os.fsdecode(target.removesuffix(b"\n"))
        if (recovery_ref_survives(ref, administrative, common, task_ref)
                and (next_ref == task_ref or (common / next_ref).parent.resolve().is_relative_to(administrative))):
            return f"ORIG_HEAD uses surviving ref {ref!r} whose target {next_ref!r} would be removed"
        ref = next_ref
    return f"cyclic ORIG_HEAD recovery chain at {ref!r}"


def recovery_blocker(repo, task_ref, merged_head, administrative=None, storage=None):
    # A retained entry can be the last reference to its old commit after earlier entries expire.
    tips = set()
    refs = (task_ref,) if administrative is None else ("HEAD", task_ref)
    if storage is None:
        storage = ref_storage(repo)
    if storage == b"files":
        oid = re.compile(rb"[0-9a-f]{%d}" % len(merged_head))
        for ref in refs:
            log = git_path(repo, "--git-path", "logs/" + ref)
            try:
                with log.open("rb") as entries:
                    for line in entries:
                        fields = line.split(b" ", 2)
                        if len(fields) != 3 or not all(oid.fullmatch(value) for value in fields[:2]):
                            return "cannot verify a task reflog entry"
                        tips.update(fields[:2])
            except FileNotFoundError:
                continue
        tips.discard(b"0" * len(merged_head))
    else:
        # Git can enumerate both endpoints for all reflogs. Its per-ref display exposes only new endpoints.
        if (any(has_reflog(repo, ref) for ref in refs) and
                git(repo, "rev-list", "--max-count=1", "--not", "--all", "--not", "--single-worktree", "--reflog")):
            return "cannot isolate the task's recovery-only commits with this reflog backend"
    if administrative is not None and root_ref_exists(repo, administrative, storage, "ORIG_HEAD"):
        if storage != b"files" and os.path.lexists(administrative / "ORIG_HEAD"):
            return "worktree has a loose ORIG_HEAD outside the active Git ref backend"
        try:
            tips.add(original_head_commit(repo, storage))
            blocker = private_recovery_chain_blocker(repo, administrative, storage, len(merged_head), task_ref)
            if blocker:
                return blocker
        except (subprocess.CalledProcessError, ValueError):
            return "cannot verify the worktree's ORIG_HEAD"
    tips.discard(merged_head.lower().encode("ascii"))
    if tips and git(repo, "rev-list", "--max-count=1", "--stdin", "--not", "--all",
                    input_data=b"\n".join(tips) + b"\n"):
        if administrative is not None:
            return ("worktree recovery history retains commits outside all current refs "
                    "(ORIG_HEAD, the worktree HEAD reflog, or the task branch reflog)")
        return "the task branch reflog retains commits outside all current refs"
    return None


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
        return recovery_blocker(repo, ref, merged_head) if local_exists else None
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
    storage = ref_storage(path)
    for name in ("MERGE_HEAD", "MERGE_AUTOSTASH", "CHERRY_PICK_HEAD", "REVERT_HEAD"):
        if root_ref_exists(path, administrative, storage, name):
            return f"worktree has an unfinished Git operation ({name})"
    for name in ("rebase-apply", "rebase-merge", "sequencer", "BISECT_START", "index.lock"):
        if os.path.lexists(administrative / name):
            return f"worktree has an unfinished Git operation ({name})"
    # Git removes these private ref namespaces with the worktree administration directory.
    if git(path, "for-each-ref", "--count=1", "--format=%(refname)", "refs/worktree", "refs/bisect", "refs/rewritten"):
        return "worktree has private refs"
    blocker = recovery_blocker(path, ref, merged_head, administrative, storage)
    if blocker:
        return blocker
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
