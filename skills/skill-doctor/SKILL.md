---
name: skill-doctor
description: Validate skill structure, metadata, resources, and optional discovery/profile parity. Use when auditing, troubleshooting, or preparing skills for synchronization or publication.
---

# Skill Doctor

## Workflow

1. Run the bundled validator from the repository root:

```powershell
python skills/skill-doctor/scripts/skill_doctor.py .
```

2. Add `--profile-root <path>` when repository-to-profile parity matters.
3. Fix errors before publishing or synchronizing. Review warnings for trigger overlap, portability concerns, and profile drift.
4. Re-run the validator after changes and report the final error and warning counts.

Use `--json` for automation and `--strict` when warnings must also fail the command.

The validator is read-only. Do not automatically rewrite skills or synchronize profiles as part of diagnosis.

Structural success is not a behavioral approval. For instruction audits, review source/target scope, existing authorization, publication defaults, external dependencies, runtime requirements, and semantic trigger overlap. Use the repository's behavioral scenarios when testing these decisions; do not infer safety from zero lexical-overlap warnings.

When auditing instruction wording or reference routing, read [instruction-writing.md](references/instruction-writing.md) for a manual semantic review. Report its findings separately from validator counts. Reading a skill for audit does not activate its workflow; this reference adds no publication or approval gate.
