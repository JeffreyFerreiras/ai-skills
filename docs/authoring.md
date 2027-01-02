# Authoring and validating skills

[Back to the README](../README.md).

## Create or edit a skill

Edit the canonical package under `skills/`. Use a focused skill such as
api-docs as a starting point. [Example](../skills/api-docs/SKILL.md)

Check host command names before adding a skill name or alias.
[Name collision history](migrations/skill-name-collisions-20260926.md)

## Spend context where it helps

Use the description to distinguish the skill from neighboring capabilities.
Keep judgment and authorization near the decision they govern. Link a reference
when the reader can tell which branch needs it. Use a helper for repeatable
operations and add a regression check for an observed failure.
[Instruction writing review](../skills/skill-doctor/references/instruction-writing.md)

## Validation

Checks run locally, per skill, when a change needs them. There is no hosted
pipeline. Use Python 3.12+ and install the dependencies:

```powershell
python -m pip install PyYAML "markdown-it-py>=3,<5"
```

Pick the checks that cover the change, from the repository root:

```powershell
python -B skills/skill-doctor/scripts/skill_doctor.py .
python -B scripts/build-docs.py --check
python -B scripts/sync-discovery.py --check
python -B scripts/bundle-design-graph.py --check
python -B scripts/bundle-video-guidance.py --check
python -B -m unittest discover -s tests -v
python -B -m unittest discover -s skills/orchestrator-mode/tests -v
```

For changes to the C# review harness, run
`python -m unittest discover -s skills/clean-code-review/tests -v`.
The graph engine has its own contributor checks.
[Graph validation](../skills/software-engineering-graph/README.md#contributor-validation)

Edit shared design resources in their canonical directory and regenerate with
`python scripts/bundle-design-graph.py`. Edit shared video guidance under
`shared/video-production/` and regenerate with
`python scripts/bundle-video-guidance.py`. Run both from the repository root.
[Design resources](../shared/design-graph/README.md)

For new system design videos, use `$system-design-video` to storyboard every
shot and render the cut in one assignment. For an existing export,
skip straight to read-only QA. Keep private records outside this repository.
[Video workshop](../shared/video-production/workshop/00_START_HERE.md) · [System Design Video](../skills/system-design-video/SKILL.md) · [Archived workflow](../tools/system-design-video/legacy-workflow.md)

## Behavioral evaluation

Use the behavioral scenarios for changes to routing, authorization, or model
behavior. [Behavioral scenarios](../tests/behavioral/README.md)

## Prevent catalog drift

Run `python scripts/build-docs.py` after changing a skill name or UI summary.

## Package the claude.ai plugin

Claude and Codex follow the same steps, from the repository root. When asked to
release or update the skills for both, first update the two local profiles from a
current checkout. The request must cover profile sync. Preview each one:

```powershell
python -B skills/sync-agent-skills/scripts/sync_agent_skills.py sync-from-master --master . --target-root "$HOME/.claude/skills" --all
```

```powershell
python -B skills/sync-agent-skills/scripts/sync_agent_skills.py sync-from-master --master . --target-root "$HOME/.agents/skills" --all
```

Then repeat each command with `--apply --force`. Claude Code reads
`~/.claude/skills`, or `$CLAUDE_CONFIG_DIR/skills` when set. Codex reads
`~/.agents/skills`. [Sync rules](../skills/sync-agent-skills/SKILL.md)

Then build the plugin:

```powershell
python -B scripts/build-plugin.py
```

It writes `tmp/ai-skills-plugin.zip` from the skills committed at `HEAD`, with
one `.claude-plugin/plugin.json`. It stops if a skill has no `SKILL.md`, a second
`plugin.json` appears or the claude.ai file or size limit is exceeded.

Report the skills it lists as possibly unable to work in the cloud. The list
comes from a text scan of each `SKILL.md` and its scripts, so confirm a flag
before relying on it. Upload the zip at [claude.ai/plugins](https://claude.ai/plugins);
uploading publishes the skills to that account, so leave it to the user.

## Maintain visuals

Check both color schemes and a narrow viewport after changing the README visuals.
Supply alt text and include essential diagram information in the surrounding prose.
[Generation prompts](assets/skill-lifecycle-prompts.txt) · [Editable mobile asset](assets/skill-lifecycle-mobile.svg)
