# Codex

`agents/openai.yaml` sets `allow_implicit_invocation: false`, so activation is manual.
Use the Codex app thread tools. A plain CLI without them cannot create, read or
message other chats.

| Action | Tool |
| --- | --- |
| Rename this chat | `set_thread_title` with `title: "supervisor"` and no `threadId` |
| Find and read chats | `list_threads`, `read_thread` |
| Choose a saved project | `list_projects`, before `create_thread` |
| Start a chat | `create_thread` |
| Message a chat | `send_message_to_thread` |
| Check without waiting | `wait_threads` with `timeoutMs: 0`, where supported |

`create_thread` exposes no idempotency key. Record the returned `threadId` and host.
If setup returns only a pending `clientThreadId`, never use it to read, wait or send.
Find the chat on the intended host and project, then verify its initial prompt and
assignment marker before binding the real thread ID.

To wait through completion, call `wait_threads` with up to eight targets and waits of
at most 60000 ms. Carry the returned per-target cursors into `afterCursor`.
