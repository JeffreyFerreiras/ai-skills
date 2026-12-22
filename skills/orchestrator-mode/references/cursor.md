# Cursor and Grok Build

## IDE

Discover chat listing, history, start, follow-up and completion controls for the
current workspace. A window launcher, chat rename, workspace move or `Subagent`
tool is not a visible chat-start control. Only rename when the user explicitly
requests it and the tool targets this chat. Never manipulate app storage.

If visible chat creation is available, match the project and checkout, start
the approved chat and verify its identity and delivery in history. Use the
host's events and final history, not elapsed time. Without access to an
existing chat, report that limitation; never substitute a new worker for it.

For authorized new work without chat creation, warn once that local subagents
will run here instead of separate chats. Use the native `Subagent` tool locally,
not cloud or worktree runners. Announce actual model and effort or disclose
unknowns. Respect the tool's restrictions on explicit selection. If an exact
pin or minimum cannot be enforced, report the conflict before dispatch.

Record the returned ID as a subagent, not a chat. Use the synchronous result
or await the native background notification without polling. Read the complete
report, verify artifacts and link the worker using its returned ID. Resume
only that ID for same-topic follow-ups; omit the model on resume. Never claim
an IDE chat was opened or archived. Progress-only requests never launch work.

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
or visibility, use the IDE rules above where available.
