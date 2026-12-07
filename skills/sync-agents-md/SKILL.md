---
name: sync-agents-md
description: Audit or synchronize AGENTS.md and equivalent agent instruction files. Use for requested instruction sync, migration, or comparison across repositories and profiles.
---

# Sync AGENTS.md

## Overview

Synchronize agent-facing markdown instructions while preserving each tool's native discovery rules, local repo context, and user-owned files.

Keep a full copy of shared guidance in each requested tool's active instruction location. Do not use symlinks, thin pointer files, or instructions to read another file as a substitute for the full content.

Prefer inventory and comparison before editing. Use the user's explicit source,
otherwise `shared/agent-instructions/portable.md` in `ai-skills`.
Timestamps indicate drift.

Apply updates only to the requested tools and repositories. Inventory other installed tools without writing to them unless cross-tool sync was requested. For skill-folder synchronization, use `sync-agent-skills` instead.

## Master Repository (`ai-skills`)

The portable source lives in `shared/agent-instructions/portable.md` in
`https://github.com/JeffreyFerreiras/ai-skills.git`. The repository root
`AGENTS.md` supplies local instructions for work in `ai-skills`.

## Source Model

- The user's explicit source or target always wins.
- Preserve project-specific instructions such as build commands, test steps,
  and architecture notes when syncing the portable source into a repository.
- Compare candidate files before writing. If local files contain unique project facts, preserve or merge them rather than obliterating project-specific context.
- Put the complete canonical guidance in each requested tool's active instruction file. Preserve valid tool-specific additions by merging them with the full shared content. Transform the wrapper or filename only when the tool requires it.

## Profile Sync Targets

Use these as default profile-level targets after confirming what exists locally:

- Codex: `$CODEX_HOME/AGENTS.md`, defaulting to `~/.codex/AGENTS.md`. Inspect `AGENTS.override.md` for precedence and preserve explicitly configured alternatives.
- Claude: `~/.claude/CLAUDE.md`
- OpenCode: `~/.config/opencode/AGENTS.md`. Confirm the active config directory with `opencode debug paths` and honor configured alternatives. OpenCode V2 does not fall back to `CLAUDE.md`; keep configured `instructions` files as additions to the full shared guidance.
- Cursor: the verified active User Rule or profile rule under `~/.cursor/rules/`. This machine has `~/.cursor/rules/ai-skills.mdc` as a candidate; verify that Cursor loads it. Keep required rule frontmatter. Do not assume `~/.cursor/AGENTS.md` loads globally merely because it exists.

Codex's shared skills may live under `~/.agents/skills`; this does not change where Codex loads its global `AGENTS.md`.

Create missing parent directories when the target path is clear. Back up existing target files before overwriting them.

## Workflow

1. Locate candidate instruction files before editing. Identify the master `ai-skills` repository (`https://github.com/JeffreyFerreiras/ai-skills.git`) or target repository files.
2. Inventory each file's path, size, modified time, and apparent purpose. Use `rg --files -g "AGENTS.md" -g "CLAUDE.md" -g "copilot-instructions.md"` for fast discovery — avoid `Get-ChildItem -Recurse` which is slow.
3. Identify the requested source or use `shared/agent-instructions/portable.md`.
4. Identify targets:
   - Repository-local targets in target projects: `AGENTS.md`, `.cursor/rules/`, `.github/copilot-instructions.md`, `CLAUDE.md`.
   - Profile-level targets for requested tools: `$CODEX_HOME/AGENTS.md` (default `~/.codex/AGENTS.md`), `~/.claude/CLAUDE.md`, OpenCode's active config directory `AGENTS.md` (default `~/.config/opencode/AGENTS.md`), and the verified Cursor instruction location. Prefer configured active files over assumed defaults.
5. Compare overlapping guidance by topic, not only by filename.
6. Decide whether to copy verbatim, merge, or transform:
   - Copy the full shared body when the target supports `AGENTS.md` semantics.
   - Merge the full shared body with valid target-specific or repo-specific guidance.
   - Transform the complete body when the target requires another format, such as Cursor rule frontmatter or VS Code prompts.
7. Before writes, state each target path and whether the operation will create, copy, merge, transform, or replace.
8. Back up existing targets with timestamped names before replacement or substantial rewrite.
9. Validate by rereading changed files, confirming each active target contains the full shared guidance, and checking markdown/frontmatter. Verify the target tool loads the destination, including any override precedence; file existence alone is not discovery evidence.

## File Discovery

Read `references/profile-files.md` when choosing target paths or when the user's request mentions VS Code, Cursor, Claude, Codex, Copilot, OpenCode, profile instructions, or cross-tool sync.

For repository-local work, check likely paths:

```text
AGENTS.md
AGENTS.override.md
.github/copilot-instructions.md
.github/prompts/*.prompt.md
.cursor/rules/*.mdc
.cursor/rules/*.md
CLAUDE.md
```

Use `rg --files -g "AGENTS.md" -g "CLAUDE.md" -g "copilot-instructions.md" -g "*.prompt.md" -g "*.mdc"` from the relevant root. This is significantly faster than `Get-ChildItem -Recurse` on Windows.

## Merge Rules

Keep shared guidance portable:

- Preserve concrete project facts, commands, conventions, and safety rules.
- Preserve the priority `AGENTS.md` as the complete shared content in each active profile target.
- Remove chat-history details, stale task notes, and one-off implementation plans unless the user asks to keep them.
- Remove accidental duplication within one target, but keep full copies across the requested tools.
- Avoid secrets, tokens, private URLs, and credentials.
- Avoid absolute machine paths unless the file is explicitly profile-local.
- Prefer concise imperative instructions.
- Keep tool-specific additions thin and clearly labeled without shortening the shared guidance.

When conflicts appear, report the conflict and use the more specific local instruction for that target unless the user names a different source of truth.

## Write Safety

Use dry-run style reporting before cross-profile writes. Do not delete unrelated profile files. Do not overwrite a target without a backup. Do not modify global editor settings unless the request explicitly includes discovery or settings sync.
