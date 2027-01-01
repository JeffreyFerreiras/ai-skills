---
name: git-push
description: Commit and push all pending changes in the current Git repository when the user explicitly requests it, including changes made by others.
---

# Git Push

Use this skill only when the user explicitly asks to commit and push all pending changes. That
request authorizes including tracked and untracked changes regardless of who made them; do not
discard or selectively omit another person's work because of its origin.

The request includes pulling, merging and retrying the push without asking for confirmation.
Keep both histories. Never force-push, rebase, discard work or guess a missing upstream.
Skip tests, builds, linting, reviews and unrelated checks unless explicitly requested.

1. Run `git add -A` to stage all changes.
2. Read only enough staged diff information to write an accurate commit message, then run
   `git commit -m "<message>"`. If there is nothing to commit, still continue to step 3.
3. Run `git pull --no-rebase --ff --no-edit` against the current branch's configured upstream.
   Fast-forward when possible and merge divergent histories automatically.
4. If the merge conflicts, inspect the conflicting changes and their intent. Resolve compatible
   edits yourself, preserving both sides. Stage only the resolved paths and finish the merge
   with `git commit --no-edit`. Ask only when a conflict cannot be resolved safely. Leave the
   merge in progress, name the affected paths and ask the specific question needed to finish.
5. Run `git push`. If the upstream advanced again and Git rejects the push as non-fast-forward
   or fetch-first, repeat steps 3–5 automatically. If the remote keeps racing after two retries
   or a different error blocks progress, report the blocker and preserve the local commits.
6. Briefly report the branch, final commit hash and push result.
