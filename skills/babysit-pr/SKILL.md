---
name: babysit-pr
description: Watch one GitHub PR through checks and reviews. Use when asked to watch, monitor, or babysit a PR, or when full-send or full-stop delegates monitoring.
---
# Monitor one pull request

A standalone watch only reads and reports. A delegated watch inherits the owner's
endpoint, writer, remaining budgets and limits. It sends findings to the owner, who
alone handles authorized repairs and publication. Posting a reply, resolving a
thread and merging each need their own authority.

## Read the live state

Resolve the host, repository and PR, and verify host authentication before network
CLI work. Scope every command explicitly. Read:

- draft status, exact head and base, mergeability and freshness
- review requirements, approvals and required checks
- auto-merge and queue membership
- every page of review threads and discussions

A missing page means that state is unknown. Check actionable findings against the
current source, including those from optional bots. Keep unresolved findings across
pushes and outdated anchors.

## Watch

Use one 30-minute deadline unless given another, and keep it across retries, pushes
and resumes. Look for an existing watcher before starting one. Record the target,
revisions, deadline and watcher handle.

While CI is pending, use the host's read-only PR watch if it provides one. Otherwise run a
required-check watch in the background with fail-fast and 30-second intervals.
Recheck identity and reviews no more often than every 30 seconds. Honor retry times
and allow two transient read retries within the deadline. Reread live state when the
watch exits.

Stop your own watcher, and confirm that it stopped, before a handoff, timeout,
question or replacement. Never stop another task's process. Report a stop you cannot
verify as a blocker.

If the head or base changes, retire the old watch, discard affected evidence and
read the new candidate. Report unexpected changes before any repair.

## Decide readiness

A closed or merged PR ends the task. Otherwise it is ready when it is open, not a
draft, current and free of conflicts, required checks and reviews are met, required
threads are settled, and the live revisions have not changed.

- **Standalone:** skipped or neutral results that GitHub accepts can count.
- **Delegated full-stop or full-send:** required checks must actually pass.
- **Full-stop:** auto-merge is off and there is no queue entry.
- **Full-send:** the owner rechecks immediately before merging.

Missing results never count.

## Report

Give the URL, final revisions, gates, blocker links, watcher state and next action.
Escalate incomplete evidence, blockers and exhausted budgets. Hand off when only
human approval remains. At the deadline, list the pending gates. Keep credentials
private.

Based on [Theo Browne's implementation](https://github.com/t3dotgg/tstack/blob/11e37a74d0a6868c121cd0910ab2b3bd9873b92a/skills/babysit-pr/SKILL.md). See [the MIT license](LICENSE.txt).
