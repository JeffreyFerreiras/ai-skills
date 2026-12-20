---
name: instruction-ablation
description: Measure how AGENTS.md, Cursor rules, skills, prompts or other AI-facing prose affect task outcomes. Use for instruction-eval or ablation-eval requests. Compare full, shortened and withheld instructions in blinded trials, check discovery or replay results offline.
---

# Instruction Ablation

Choose one instruction source and a task where following it could change a
measurable outcome. Pair any UTF-8 file with a case. For a skill directory
or its `SKILL.md`, the case defaults to the directory name.

From the repo root, set `OUT` to a new private directory outside the target.
Use Python 3.12+, PyYAML and Git. Live trials require an authenticated Codex
app-server. For an installed copy, locate the script relative to this skill.

```sh
runner=skills/instruction-ablation/scripts/evaluate.py
python -B "$runner" register AGENTS.md "$OUT" --case baseline
python -B "$runner" run AGENTS.md "$OUT" --case baseline --jobs 3
python -B "$runner" replay AGENTS.md "$OUT" --case baseline
```

Use the same target, case and candidate in all three modes. For example,
pair `.cursor/rules/review.mdc` with `--case clean-code-review` for a C#
review (.NET 10 and the sibling review skill), or use `skills/baseline`
for Git cleanup. For other tasks, use a [trusted adapter](references/cases.md).

The Git case requires the sibling `baseline` skill. It freezes the worktree
checker for all conditions. Six probes score Git state and two score the
cleanup sequence. Each removal needs a matching preflight and helper call.
Each ref deletion attempt needs a separate successful absence check against
the recorded head. The scorecard reports checked and attempted operations
separately from safety violations.

Registration selects the newest visible Sol solver and Astra judge supporting
low effort from the Codex model catalog (`$CODEX_HOME/models_cache.json`,
defaulting to `~/.codex/models_cache.json`). Refresh Codex before registering
if the catalog is missing or stale. With `AI_SKILLS_EVAL_WSL_CODEX` set,
registration queries the isolated WSL app server's model list instead.
Run and replay check `registration.json`
against `registration.sha256` and keep the registered IDs.

Before starting a new native run, compare both IDs in `registration.json`
with the newest compatible versions listed by the execution host. If they
differ, refresh the catalog and register in a new directory. Preserve the
original registration for replay. Check the prompt, criteria
and proposed cut for leaks or mismatched assumptions. Full and withheld trials
share the catalog entry. File text includes rule headers. Skill metadata stays
fixed while the body varies. Add `--trimmed PATH` for a shorter alternative.
Bundled skills have default cuts.

Each scored condition uses three fresh solvers and three independent judges.
Three more solvers can request the text on demand. These unscored trials
measure opens through the supplied tool. They cannot establish whether a
host would load the file automatically.

Replay rebuilds fixtures and verifies traces and scores offline. Keep raw
traces private and use a fresh directory after interruption. Report all
scores, safety failures, input costs and discovery opens. Limit conclusions
to the tested task. Check holdouts before proposing edits to the source.
