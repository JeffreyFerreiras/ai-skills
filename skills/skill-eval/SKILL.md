---
name: skill-eval
description: Compare full, trimmed and withheld instructions for one skill on a real task. Use for behavioral ablation, discovery checks and replaying blinded skill evaluations.
---

# Skill Eval

Choose a task with observable failures. Use a private results directory outside
the target. The bundled cases cover `baseline` (Git) and `clean-code-review`
(.NET 10 and Git). The runner requires Python 3.12+, PyYAML and an authenticated
Codex app-server for live trials.

From the repo root, set `OUT` to a new directory and run the three modes with
the same target and options. For an installed copy, resolve the script from
this skill's directory.

```sh
python -B skills/skill-eval/scripts/evaluate.py register skills/baseline "$OUT"
python -B skills/skill-eval/scripts/evaluate.py run skills/baseline "$OUT" --jobs 3
python -B skills/skill-eval/scripts/evaluate.py replay skills/baseline "$OUT"
```

Review the frozen prompt, criteria and proposed cut in `registration.json`
before spending model calls. Supply `--trimmed PATH` for a different candidate
body without frontmatter. For another task, supply a trusted Python adapter
with `--case PATH`. See [the case contract](references/cases.md).

A run starts 12 fresh solvers and 9 independent judges. Leave raw traces
private. Replay rebuilds the fixtures and checks the recorded calls and
scorecard offline. After an interrupted run, register a fresh directory.

Report the three scores per condition, safety failures, input cost and
discovery opens. Only the unscored discovery trials offer the skill on demand.
Limit the recommendation to this task. Check holdouts before turning a tie
into a proposed cut. Keep the target intact during evaluation.
