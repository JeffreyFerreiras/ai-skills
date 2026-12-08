---
name: baseline
description: Use after confirming an authorized task branch merge into the default branch, or when asked to return to the latest default branch and clean up verified merged branches.
---

# Return to the default branch for the next task

After a PR or direct merge, confirm the task branch merged into the default
branch before starting. Limit automatic cleanup to that task and use its
recorded head. For an explicit baseline request, follow the requested scope.

Resolve the intended repository, remote and default branch. Inspect status and
registered worktrees. Fetch the remote and prune stale tracking refs. Use the
current checkout for the next task: switch it to the default branch when clean
and available. If another worktree already holds the default branch, use that
worktree for subsequent commands and give the user its path.
Fast-forward with `git pull --ff-only`. Preserve local changes and report any
checkout that could not be switched. Name the checkout used for subsequent work.

For each task branch, compare its current local and remote tips with the head
recorded for its merge into the default branch. For squash or rebase merges,
use the merged PR's head SHA. For direct merges, verify ancestry and the task
head recorded at merge time. Skip ambiguous tips, newer work, protected or
default branches, and branches being used by another active task.

Before deleting the task worktree or either ref, run the read-only local
check [`check_worktree.py`](scripts/check_worktree.py) with `--repo`,
`--branch` and `--merged-head`. If a task worktree was created, also pass
its expected path with `--worktree`. If the check fails, keep the worktree
and both refs. If the verified worktree is still present, rerun the command
from outside it with `--remove-worktree` to remove it with external Git
filters disabled.
If removal fails, keep both refs. Before deleting either ref, repeat the
local check with `--require-removed` and the same arguments. Recheck the
ref's head and use a lease against the verified head for remote deletion.

Verify the worktree directory and registration are gone, the deleted local
and remote refs are absent, and the default checkout matches the fetched tip.
Report the checkout path, revision, cleanup counts and any branches retained
because of local files, changed tips or missing merge evidence.
