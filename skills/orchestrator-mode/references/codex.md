# Codex Desktop

Use native visible chats. Discover the current schemas for project and thread
listing, creation, history, monitoring, follow-up and archival. Use
`set_thread_title` without `threadId` only for this chat. Require explicit user
authority for starts and messages. Status requests permit observation only.

An explicitly authorized [external queue listener](queue-listener.md)
is a separate route for verified local CLI sessions already visible here.
Never transfer an active Desktop worker to it or use it to bypass host limits.

## Settings before the first and each later turn

Apply [the matching rules](../SKILL.md#match-permissions-and-speed). The current
`list_threads` and `read_thread` don't show approval or speed. Neither creation
nor messaging takes a permission field. Establish matching access and Auto
before dispatch, including for a new project's launch settings. If hidden, ask
for confirmation of the specific unknowns. Don't infer them from project identity.

Check that Fast is allowed and supported by the destination model before using
it. With an explicit user speed request covering this launch, pass the matching
`create_thread.speed` (`fast` or `standard`) for the first turn. Otherwise omit it
only if the destination default is confirmed to match. Omission selects that
default. It does not copy the parent speed. Keep `thinking` separate.

`send_message_to_thread` has no speed field. For an authorized speed setting,
use `set_thread_speed` on the exact idle worker and verify its result before
sending. It sets speed for the next turn without sending a message or
interrupting work. It cannot fix a first turn already launched. Without
authority to set speed, verify a match before sending.

## Start and confirm

1. Match the parent's exact project ID, host and checkout against
   `list_projects` and thread metadata. Disambiguate names by full path.
   Verify permissions, model and effort, visible creation, event or cursor
   monitoring and complete history before dispatch. If a required capability
   is missing, stop and apply the [chat-start rules](../SKILL.md#start-and-select-chats).
   Never use a CLI process or subagent as a Desktop chat.
2. Use [automatic local wake-ups](queue-wake.md) by default. Before each
   authorized start or follow-up, reserve a fresh job and include the worker
   step in the brief. If the user opts out or the wake-up is unsupported,
   skip the reservation and use native monitoring. For a new chat, use
   `create_thread` with the verified project target and environment, title,
   model, `thinking`, speed as above and complete brief in `prompt`.
3. Record host and thread IDs. Confirm the intended project and exposed settings, then
   verify delivery of the exact brief in `read_thread` and bind its turn ID.
   For a wake job, record the same binding with the helper immediately.
   For an authorized follow-up use `send_message_to_thread` on the verified
   idle chat and bind the new turn separately. Never infer delivery from a title.
   On an ambiguous start or send, reconcile listings and history first. If the
   exact destination and turn remain uncertain, report unknown and stop.
   Never launch or resend to resolve uncertainty.

## Monitor and verify

With an armed wake job, yield after binding unless explicitly watching in
the foreground. On an automated notice, check the job and **still verify
the worker in history**. Use native monitoring below for early notices,
missing or uncertain signals, and assignments without a callback.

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
