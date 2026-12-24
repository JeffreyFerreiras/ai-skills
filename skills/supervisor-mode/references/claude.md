# Claude

Use the Claude desktop session tools. Search for them once if they are not loaded.

| Action | Tool |
| --- | --- |
| Rename this chat | `set_session_title` with `session_id: "self"` and `title: "supervisor"` |
| Find and read chats | `list_sessions`, `list_events` |
| Choose another folder or host | `list_start_targets`, before `start_session` |
| Start a chat | `start_session` with `initiation: "user_asked"` |
| Message a chat | `SendMessage` to its `local_...` session ID |
| Check without waiting | `get_session` for its state, `list_events` for its result |

Give `start_session` a complete `prompt` and `background`, because a fresh session
sees nothing else. Set `use_worktree` to match the user's request. It cannot start a
model above this session's, so the newest eligible model is the newest one at or
below that. It also cannot grant a higher permission mode than this session has.

A send reported as `queued` or `unconfirmed` may still arrive. Do not repeat it.

The app sends this chat a note when a session it started ends a turn, so do not poll
those sessions. A note is a report to verify, not proof. For other sessions, use
spaced reads while monitoring is requested.

Without the desktop tools, Claude Code can list and message running sessions with
`ListAgents` and `SendMessage`. It cannot start a separate chat, so give the user the
prompt to paste into a new one.
