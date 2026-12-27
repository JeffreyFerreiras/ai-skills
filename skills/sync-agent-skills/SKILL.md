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

For ordinary unsigned skill replacements, preview lists installed-only
settings that stay live, including with `--no-backup`. At the skill root,
keep `state` for a single UTF-8 value using letters, digits, underscores,
spaces, dots or hyphens. Keep `settings.json`, `state.json` and
`preferences.json` for UTF-8 JSON objects. Reject `NaN`, `Infinity` and
`-Infinity` literals at any depth. Check selected settings before creating
profile locks and validate again under lock before replacement. Source files with matching
names win. Stop on ambiguous names, links, executable settings, alternate
streams or invalid content. Other installed-only files stay out of the
new copy. Check for additional runtime data before replacement. This
policy does not apply to signed installs, external bundles or exports.

Unsigned sync skips `__pycache__` and folders with a valid `CACHEDIR.TAG`.
When a .NET project's `obj` contains `project.assets.json` and matching
NuGet metadata, copy and comparison skip recognized generated files.
Keep Git-tracked files, unfamiliar entries and ordinary `obj` folders.
Signed sync verifies the complete committed inventory.

Keep one backup for each target in `.sync-agent-skills-backups` beside
the profile skills directory. Use `--backup-root` for a separate location
outside the source and all discovery roots. The legacy VS Code settings
helper uses the same policy beside the settings directory. Preview shows
the saved path and any planned recycling. Each target has a directory
containing `previous` and `owner.json`. Keep them together.

Changing `--backup-root` rotates the same target's previous backup.
Sync records each explicit root once under `.sync-agent-skills-locations`
beside the profile skills directory. Preserve these records across runs.
Sync checks recorded locations and the default root before replacement.
It stops on conflicting backups, invalid records or unavailable prior
roots. A location record alone never authorizes recycling. Legacy copies
in unrecorded locations remain untouched.

Before replacement, recycle only a verified, unchanged backup of that
target. Rotation uses the Windows Shell Recycle Bin with a per-item
check that blocks permanent deletion, or `gio trash` on other systems.
If recycling fails or the backup cannot be verified, stop and report
the path. Preserve legacy backups,
unknown data and interrupted transactions. Never delete a backup
permanently or retry with `--no-backup` to bypass a failure.

Sync checks the published backup against the original data and ownership
record before installation and during cleanup. If verification fails
before installation, sync restores the displaced copy. After installation
it checks the displaced data and recycles the whole rollback directory.
This keeps last-minute edits recoverable even with `--no-backup`, which
skips the managed backup. If cleanup fails, inspect the reported rollback
path or trash location and preserve concurrent edits before retrying.
During self-update, sync keeps using the helpers loaded from the running
installation until the process exits.

Confirm Codex discovery across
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
