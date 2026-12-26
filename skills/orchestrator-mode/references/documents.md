# Document work

Confirm the canonical path or page, audience, source version and owner. Keep
one writer chat, which makes every edit, commit and publication. For a
user-reviewed checkout request in-place edits, staging only owned changes, and
the staged diff. Stop on overlapping user hunks. Save and proofread drafts
before review. Approval of text alone does not authorize commit, publication or
sharing.

Before an authorized publish verify the reviewed diff, no waiting edits,
destination, permissions and current page version. Stop on drift or new edits.
After publication read back the page, version, editor and links. Record draft
copies for later cleanup.

## Default task list

If the user gives no path, use the `orchestrator/` folder under the shared
Claude Code/Codex agent profile where `$sync-agent-skills` installs skills.
The default is desktop-inaccessible. If the user gives a folder, use that.

**Find:** use the path in the conversation record and confirm the owner line. If
the path is lost, search the folder for an owner line with this chat's
identifier. Never match on title or file name. Keep that file, name included,
through compaction, later dates and chat renames.

**Create:** if none is yours, create the folder if missing and a file named
`TODO-<topic>-orchestrator-YYYY-MM-DD.md`, for example
`TODO-albanian-translator-orchestrator-2026-12-24.md`. Wait until the topic is
clear.

- Topic: the short topic in this chat's title, without emoji, Jira key or
  "Orchestrator". Use lowercase ASCII letters and digits; turn every other run
  into one hyphen and trim the ends. If nothing remains, use `chat`.
- Date: the local creation date.
- Name taken: append `-2`, then `-3` and so on before `.md`. Never overwrite.

Start the file with a heading, then the owner line:

`Owner chat: <title> (<link or host ID>), started YYYY-MM-DD. Other orchestrators keep their own file.`

Without a link or host ID, generate a unique ID. Keep the identifier and file
path in the conversation record.

**Exact file given:** use it under its own name and add the owner line if missing.
If the line names another orchestrator, don't write to it; ask for another path.

**Shared `TODO.md`:** leave it alone unless its contents clearly show this
orchestrator owns it. Then add the owner line if missing and keep using it.
