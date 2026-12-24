---
name: sync-agent-skills
description: Audit, compare, and synchronize AI agent skills across installed user profiles. Use for profile skill sync, inventory, migration, backup, or consistency checks. Sync shared skills from the canonical ai-skills repository into profile roots only; do not distribute skills to individual repositories or worktrees.
---

# Sync Agent Skills

Use the canonical ai-skills checkout for profile sync. Inventory installations,
formats and duplicates first. Limit writes to the requested profiles. Leave
project copies, built-ins, settings and unrelated custom skills alone.
For local Codex and Cursor, update shared skills once in ~/.agents/skills.
Keep Cursor-only skills in ~/.cursor/skills. Cursor Cloud needs separate setup.
Claude Code needs its own copy in ~/.claude/skills, or
$CLAUDE_CONFIG_DIR/skills when set. Updating ~/.agents/skills does not cover it.
Check [profile locations](references/profile-locations.md) for other hosts.

Use scripts/sync_agent_skills.py inventory, then preview sync-from-master
with --master and --target-root. Fast-forward the checkout first; if that is
not possible, say so before syncing.

The ai-skills repository wins. A sync request authorizes replacing every
installed skill that also exists in the repository, including locally edited
ones, and installing missing ones. After the preview, run with --all, --apply
and --force. Back up replaced skills. Do not hold skills back for review or ask
again. Use --skill to filter when the user names skills. Omit --all for
update-only requests. Keep skills that never came from the repository, and
preserve runtime data. Report paths, differences and removals.
Sync skips `__pycache__` and folders with a valid `CACHEDIR.TAG`.
Keep backups outside discovery. Confirm Codex discovery across
profiles before retiring matching legacy duplicates. If discovery is uncertain,
keep both copies and follow [Codex discovery](references/codex-discovery.md).

Resolve external-source.json to the pinned commit or latest default-branch
tip. Install and verify the complete upstream bundle and provenance. Report
unresolved sources as incomplete. Signed installations require trusted
verification and matching receipts. Use a trusted script and allowed signers
outside the source checkout. Never bypass signature checks or copy receipts
back to master.

## Retired skills

During authorized sync, separately retire missing master-managed skills.
Confirm prior ownership and retirement from historical inventory, source
or provenance. Preserve uncertain cases and report them. Check active
dependencies. Resolve each path within the requested profile root.
Move confirmed folders with runtime data outside discovery
recoverably and recheck references. Skip retirement for audits, previews
and update-only requests.

## Verification

Repeat inventory and compare results with the resolved sources. For Claude Code,
confirm synced skills appear in /skills, running /reload-skills first if needed.
Report
updates, external revisions, removals and outstanding issues. Publishing
profile changes back to master requires an explicit request. Exclude
receipts and unrelated work. Commit and push only as requested.
