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

The repository is also a plugin marketplace: `.claude-plugin/marketplace.json`
offers its root as the `ai-skills-jeffrit` plugin. The user adds it once at
[claude.ai/plugins](https://claude.ai/plugins) with **Add**, **Add marketplace**,
`JeffreyFerreiras/ai-skills`, then turns on **Sync automatically**. After that,
merges to `master` publish to that account without an upload. The committed
manifest has no `version`, so that each commit can count as an update.

Claude and Codex follow the same steps, from the repository root. Steps 2 and 4
build and upload a zip, for when the marketplace is not in use.

### 1. Start from a current master

Both the sync and the zip should ship the same commit. Continue only if the
status is empty and the pull succeeds:

```powershell
git switch master
```

```powershell
git pull --ff-only
```

```powershell
git status --porcelain
```

### 2. Build the plugin

```powershell
python -B scripts/build-plugin.py
```

It writes `tmp/ai-skills-plugin.zip` from the skills committed at `HEAD`, with
the committed `.claude-plugin/plugin.json` plus a version from the commit count. It stops, leaving no
zip, if a skill has no `SKILL.md`, a second `plugin.json` appears or the
claude.ai file or size limit is exceeded.

Report the skills it lists as possibly unable to work in the cloud. The list
comes from a text scan of each skill's Markdown and scripts. It can flag a
portable skill and miss a dependency, so open the named file before relying on a
flag and do not present unlisted skills as verified.

### 3. Update the local profiles

Do this only when asked to update both agents; the request must cover profile
sync. Follow the whole [sync-agent-skills workflow](../skills/sync-agent-skills/SKILL.md),
including retired skills and verification. Preview each profile:

```powershell
python -B skills/sync-agent-skills/scripts/sync_agent_skills.py sync-from-master --master . --target-root "$HOME/.claude/skills" --all
```

```powershell
python -B skills/sync-agent-skills/scripts/sync_agent_skills.py sync-from-master --master . --target-root "$HOME/.agents/skills" --all
```

Then repeat each command with `--apply --force`. Codex reads `~/.agents/skills`.
Claude Code reads `~/.claude/skills`; if `CLAUDE_CONFIG_DIR` is set, replace that
target with `$env:CLAUDE_CONFIG_DIR/skills`.

### 4. Upload

Leave the upload at [claude.ai/plugins](https://claude.ai/plugins) to the user,
since it publishes the skills to that account. Anthropic does not document
replacing an uploaded zip; if the new version does not take, remove the old
plugin and upload again.

A plugin on the account also
[syncs into Claude Code](https://claude.com/docs/plugins/platform-support), so
it would list each skill a second time beside the synced profile copy. To keep
only the profile copies, find the plugin's ID and disable it:

```powershell
claude plugin list
```

```powershell
claude plugin disable ai-skills-jeffrit@synced
```

## Maintain visuals

Check both color schemes and a narrow viewport after changing the README visuals.
Supply alt text and include essential diagram information in the surrounding prose.
[Generation prompts](assets/skill-lifecycle-prompts.txt) · [Editable mobile asset](assets/skill-lifecycle-mobile.svg)
