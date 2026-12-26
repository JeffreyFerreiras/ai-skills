# Codex Desktop

Use native visible chats. Discover the current schemas for project and thread
listing, creation, history, monitoring, follow-up and archival. Use
`set_thread_title` without `threadId` only for this chat. Require explicit user
authority for starts and messages. Status requests permit observation only.

## Start and confirm

1. Match the parent's exact project ID, host and checkout against
   `list_projects` and thread metadata. Disambiguate names by full path.
   Verify permissions, model and effort, visible creation, event or cursor
   monitoring and complete history before dispatch. If a required capability
   is missing, stop and apply the [chat-start rules](../SKILL.md#start-and-select-chats).
   Never use a CLI process or subagent as a Desktop chat.
2. Use `create_thread` with the verified project target and environment, title,
   model, `thinking` and complete brief in `prompt`. Set speed only on explicit
   request. No CLI listener, callback or shared inbox is required.
3. Record host and thread IDs. Confirm the intended project and settings, then
   verify delivery of the exact brief in `read_thread` and bind its turn ID.
   For an authorized follow-up use `send_message_to_thread` on the verified
   idle chat and bind the new turn separately. Never infer delivery from a title.
   On an ambiguous start or send, reconcile listings and history first. If the
   exact destination and turn remain uncertain, report unknown and stop.
   Never launch or resend to resolve uncertainty.

## Monitor and verify

Batch active `wait_threads` targets with each `hostId`, `threadId` and latest
`afterCursor` where available. Rotate batches within host limits. Process all
returned changes before advancing each cursor. With native completion events,
match the same identities and reconcile missed events after reconnecting.
A timeout means no confirmed change. Continue the watch within its authority.

Read changed or attention-needed threads first. Match the exact host, thread
and assigned turn in history. Page through turns and items as needed. Require
successful terminal state and the complete final response for that turn.
A preview, idle signal, newer turn or partial output cannot establish success.
Verify requested artifacts and supporting evidence before releasing dependent
work. If history is truncated or inaccessible, report the gap and keep that
work blocked. Use an authorized file only when additional evidence is needed.
