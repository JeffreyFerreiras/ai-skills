# Mixed CLI

Use [mixed_cli.py](../scripts/mixed_cli.py) for explicitly requested cross-client
assignments or standalone Cursor Agent CLI workers. Keep other same-client
chats on their native controls.

## Listener preflight

For both listeners, [match permissions and speed](../SKILL.md#match-permissions-and-speed)
before each launch or resume. Check the installed client's flags and effective
settings for that exact invocation, including writable roots and approval rules.
The listeners compare declared levels, Auto approval and response speed.
`--verified-worker-approval` and `--verified-worker-speed` record your preflight
in the command. They neither set nor prove those values on the worker.

- [Codex flags](../scripts/codex_permissions.py) use `--approve-for-me` for
  workspace-write. For read-only, require independently enforced Auto with
  `--sandbox read-only`. Never use the workspace-write flag to get Auto there.
- Claude uses `--permission-mode auto`. Verify filesystem limits independently.
- Cursor supports only read-only Ask here. Verify Auto independently.

These adapters have no general speed switch. Require verified matching speed
through the host for this invocation. If a necessary explicit control isn't
supported by the adapter or enforcement is uncertain, stop and explain the gap.

## Run and verify

Confirm both clients use the intended account, cwd and project. Verify persisted
sessions are user-accessible, and register a host completion notification before
launch. If unavailable, follow the [chat-start rules](../SKILL.md#start-and-select-chats).

Write `<job>.brief.md` in the authorized private inbox. Launch from the parent's
working directory with a unique job per turn. The first argument names the worker.
Replace all example settings with verified values.

```sh
python -B "<skill>/scripts/mixed_cli.py" claude audit-01 --inbox "<inbox>" --parent-level read-only --level read-only --parent-approval auto --verified-worker-approval auto --parent-speed standard --verified-worker-speed standard --model "<model>" --effort high
python -B "<skill>/scripts/mixed_cli.py" codex check-01 --inbox "<inbox>" --parent-level workspace-write --level workspace-write --parent-approval auto --verified-worker-approval auto --parent-speed fast --verified-worker-speed fast --model "<model>" --effort high
python -B "<skill>/scripts/mixed_cli.py" cursor inspect-01 --inbox "<inbox>" --parent-level read-only --level read-only --parent-approval auto --verified-worker-approval auto --parent-speed standard --verified-worker-speed standard --model "<exact-cursor-model-id>"
```

Cursor defaults to `cursor-agent`. Use `--executable` for a verified `agent`
binary. Pass the exact effort-bearing model ID from the live catalog, not a
separate effort flag. This adapter supports Ask mode only. Never enable force
or trust flags. For writes use an authorized native chat with verified limits.

Check exposed settings against preflight. Claude must report its stop reason
and permission denials in the result. Wait for command completion and match
the receipt to the job and session.
Only the listener writes `<job>.report.md`. Verify `<job>.status.json` before
using the complete report. Inspect `<job>.events.jsonl` on uncertainty.
Only resume a verified idle session with `--resume <id>` and a fresh job name.
The final `RESUME` line is a receipt for the parent, never a shell command.
