# Claude desktop

Rename this chat with `set_session_title` and `session_id: "self"`.

List projects by host and match the exact workspace. Use Desktop's own controls
to [match permissions and speed](../SKILL.md#match-permissions-and-speed) before
starting or continuing visible chats. Keep host ID, chat ID and cursor together.
If chat creation is missing or refused, follow the
[chat-start rules](../SKILL.md#start-and-select-chats).

Rotate compact status waits across hosts, capped at 60 seconds or the host
limit, whichever is lower. Advance cursors only after processing returned events.
Read full history and inbox reports on state changes. A timeout is not idle.
Confirm delivery, interruption and archival against the same host and chat.
