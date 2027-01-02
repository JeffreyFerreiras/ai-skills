# ai-skills

Edit canonical skill packages under `skills/`. Regenerate the catalog or
bundles when their inputs change. [Authoring guide](docs/authoring.md)

Keep writes within the requested scope and preserve existing user work.
Profile sync and publication require the user's authorization.
Do not write code comments, except documentation comments; let names,
structure, and tests carry the meaning.
[Portable profile guidance](shared/agent-instructions/portable.md)

## Plugin package

To update Claude and Codex and package the skills for claude.ai, follow
[the packaging steps](docs/authoring.md#package-the-claudeai-plugin).

## Verification

Run the smallest set of project checks that covers changed behavior and
affected contracts. For documentation-only changes, inspect the diff and
check changed links. Report the commands, results, and any required checks
still pending. Checks run locally; there is no hosted pipeline.
[Local checks](docs/authoring.md#validation)

## Merged branches

After confirming an authorized merge of a task branch into the default
branch, run `baseline`. The merge authorization includes cleanup of that
task. Before cleanup, verify that any task worktree is at the expected path
and clean, and that each remaining branch ref matches the task branch head
recorded for that merge.
Preserve uncommitted or newer work and report any blocked cleanup.
[Baseline skill](skills/baseline/SKILL.md)

## Vault

Use `$vault-memory-access` for recall and when prior decisions, preferences,
project history, or lessons matter. Before significant work in an established
project, make one focused, read-only lookup in the configured vault. Reuse
relevant results while the scope and facts hold. Cite notes you rely on.
Update memory only on request.
