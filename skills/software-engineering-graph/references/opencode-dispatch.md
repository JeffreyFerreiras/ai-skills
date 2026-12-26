# External dispatch checks

The deprecated `opencode-go/muse-spark-1.3-contributor` ID remains recognizable
for approved history and explicit selections. The catalog accepts `minimal`,
`low`, `medium`, `high` and `xhigh` and binds `dispatch_runtime: opencode-cli`.
Neither the catalog nor a historical approval establishes live permission.
The Supervisor alone operates the ledger. It never launches agents automatically.

Before approval, before claiming and again before sending data, require current
evidence for all of the following, including on resumes and retries.

- Verify that user authorization covers this provider, exact route and data.
  Reuse existing authorization within its scope.
  Verify provider and intermediary data use, training, retention and region
  against the repository, workspace and user restrictions. Contributor terms
  may permit training on prompts and completions. Account for code and tool output.
- Verify live account access, `opencode --version`, and the exact model, release,
  approved effort variant and required tools with `opencode models opencode-go --verbose`
  and current provider evidence. Block deprecated, missing or ambiguous routes.
- Verify included allowance and a hard stop at shared limits with no overages,
  paid fallback or Extra Usage. Check current input, output and cache charges.
  Use read-only evidence. Never alter billing, permissions or provider settings.

If any check fails or is unknown, stop before claim or launch. Report the gap.
A replacement after initialization requires a new run, plan and human approval.
Never silently substitute a native agent, another model or a different effort.

After the normal claim, make one bounded prompt from the claimed branch envelope and selected
role contract. Give the worker its goal, allowed paths and effects, input references, output
contract, validation or read-only condition, and stop condition. State that other agents may
work in the checkout and that unrelated changes must be preserved. Do not pass the ledger path,
operation IDs, unneeded files, secrets, or broad Git, publication, or cleanup authority.
The claimed envelope carries `dispatch_runtime: opencode-cli`; treat a missing or different
value for a Muse branch as a plan/envelope mismatch and stop.
Only the execution-plan-authorized Pull Request Engineer may receive the separately approved
publication effects. A Muse publication selection does not grant them by itself.

If eligible, launch a separate OpenCode CLI session in the intended workspace
with the approved model and variant. Pass the bounded prompt as one argument.
Verify effective permission enforcement before launch. Never broaden access.
Prompt limits alone cannot confine tools or files. For a read-only role, inspect status and the scoped diff afterward and
reject unexpected changes. For a writer, inspect all changed paths and run the approved focused
checks. A zero exit status or worker claim alone is not accepted evidence.

Wait for the same process to finish and retain its exit status and output. If it times out or is
interrupted, treat the outcome as unknown. Inspect the process/session and workspace before
retrying; do not launch a duplicate while the first may still run. Record the branch result
through the normal fenced ledger operation only after checking its output contract and evidence.
OpenCode session usage is not parsed by the Codex JSONL usage reducer. Report its token usage as
unavailable unless a separately supported accounting source is added; do not infer savings from
catalog prices or elapsed time.

Direct Evidence Scout and Validation Executor helpers have a separate allowance and register.
Muse is not accepted in that allowance. Adding a helper route would require verified per-child
confinement and a compatible register lifecycle.
