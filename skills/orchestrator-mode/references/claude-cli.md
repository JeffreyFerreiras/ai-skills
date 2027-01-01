# Claude Code CLI

Discover native background session launch, listing, history, resume and idle
subscriptions. [Match permissions and speed](../SKILL.md#match-permissions-and-speed)
on launch and resume. Use `--permission-mode auto` where supported and permitted.
Check filesystem limits and speed separately. Verify the launch creates a
separately accessible chat in the intended directory.
Subscribe before dispatch, record the session and match
idle events to its latest turn. Require a report in the authorized inbox;
if unavailable for read-only work, collect the full final response from history.

Resume by exact ID with the authorized brief. Never infer delivery from idle
alone. If launch is missing or refused, follow the
[chat-start rules](../SKILL.md#start-and-select-chats).
