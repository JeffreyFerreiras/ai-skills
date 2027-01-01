# Cursor and Grok Build

[Match permissions and speed](../SKILL.md#match-permissions-and-speed) on
every turn. Ask mode alone doesn't establish Auto approval. Use a model variant
for speed only when the current catalog confirms that mapping.

## IDE

Discover chat listing, history, start, follow-up and completion controls for the
current workspace. A window launcher, chat rename, workspace move or `Subagent`
tool is not a visible chat-start control. Only rename when the user explicitly
requests it and the tool targets this chat. Never manipulate app storage.

If visible chat creation is available, match the project and checkout, start
the approved chat and verify its identity and delivery in history. Use the
host's events and final history, not elapsed time. Report inaccessible chats.
Never replace them with new workers.

Announce the chat's actual model and effort or disclose unknowns. If an exact pin
or minimum cannot be enforced, report the conflict before dispatch. Resume the
same chat for same-topic follow-ups and keep its model. Never claim an IDE chat
was opened or archived without verifying it. Progress-only requests never
launch work.

If visible chat creation is missing, use a Cursor Agent CLI session when it
meets the requirements below. If none qualifies or a start is refused, follow the
[chat-start rules](../SKILL.md#start-and-select-chats). Never use the `Subagent`
tool here; a worker chat may use its own.

## Cursor Agent CLI

Verify `cursor-agent --help` or the equivalent `agent` binary and its live
model listing. The editor's `cursor --chat` opens a window; it does not
implement this protocol. Require support for stdin, Ask mode, stream JSON,
model selection and session persistence. Verify user access and host completion
delivery before using a CLI session as a visible worker.

Use the [CLI listener](mixed-cli.md) with worker `cursor` from the parent's
working directory. Match `system/init` and the terminal result by session ID.
Only resume an idle session created or explicitly selected for this assignment.
Use a fresh job name for each turn. If the CLI lacks the required permissions
or visibility, use a visible IDE chat where available, or else follow the
[chat-start rules](../SKILL.md#start-and-select-chats).
