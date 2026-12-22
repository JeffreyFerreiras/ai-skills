# Claude desktop

List projects by host and match the exact workspace before starting visible
chats. Keep host ID, chat ID and cursor together. Search for chat creation
again with a larger limit if missing, then apply the
[fallback](../SKILL.md#start-and-select-chats).

Rotate compact status waits across hosts, at most 60 seconds per wait or the
smaller host limit. Advance cursors only after processing returned events.
Read full history and inbox reports on state changes. A timeout is not idle.
Confirm delivery, interruption and archival against the same host and chat.
