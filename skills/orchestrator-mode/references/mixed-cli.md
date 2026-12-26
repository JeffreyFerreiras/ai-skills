# Mixed CLI

Use [mixed_cli.py](../scripts/mixed_cli.py) for explicitly requested cross-client
assignments or standalone Cursor Agent CLI workers. Keep other same-client
chats on their native controls.
Confirm both clients use the intended account, cwd and project. Verify persisted
sessions are user-accessible, and register a host completion notification before
launch. If unavailable, follow the [chat-start rules](../SKILL.md#start-and-select-chats).

Write `<job>.brief.md` in the authorized private inbox. Launch from the parent's
working directory with a unique job per turn. The first argument names the worker.

```sh
python -B "<skill>/scripts/mixed_cli.py" claude audit-01 --inbox "<inbox>" --parent-level read-only --model "<model>" --effort high
python -B "<skill>/scripts/mixed_cli.py" codex check-01 --inbox "<inbox>" --parent-level workspace-write --level read-only --model "<model>" --effort high
python -B "<skill>/scripts/mixed_cli.py" cursor inspect-01 --inbox "<inbox>" --parent-level read-only --model "<exact-cursor-model-id>"
```

Cursor defaults to `cursor-agent`. Use `--executable` for a verified `agent`
binary. Pass the exact effort-bearing model ID from the live catalog, not a
separate effort flag. This adapter supports Ask mode only. Never enable force
or trust flags. For writes use an authorized native chat with verified limits.

Verify flags against installed versions. Claude must report its stop reason
and permission denials in the result. Claude plan and acceptEdits modes
are not filesystem sandboxes. Require independent enforcement of the parent's
limits and approval policy before launch. If uncertain, stop. For every client,
wait for command completion and match the receipt to the job and session.
Only the listener writes `<job>.report.md`. Verify `<job>.status.json` before
using the complete report. Inspect `<job>.events.jsonl` on uncertainty.
Only resume a verified idle session with `--resume <id>` and a fresh job name.
The final `RESUME` line is a receipt for the parent, never a shell command.
