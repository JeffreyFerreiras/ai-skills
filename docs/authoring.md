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

Use Python 3.12+ and install the dependencies listed in the repository workflow.
For changes to the C# review harness, run
`python -m unittest discover -s skills/clean-code-review/tests -v`.
The graph engine has its own contributor checks.
[Repository workflow](../.github/workflows/validate.yml) · [Graph validation](../skills/software-engineering-graph/README.md#contributor-validation)

Edit shared design resources in their canonical directory and regenerate with
`python scripts/bundle-design-graph.py`. Edit shared video guidance under
`shared/video-production/` and regenerate with
`python scripts/bundle-video-guidance.py`. Run both from the repository root.
[Design resources](../shared/design-graph/README.md)

For new system design videos, use `$system-design-video` to storyboard every
shot and render the cut in one GPT-6.3 assignment. For an existing export,
skip straight to read-only QA. Keep private records outside this repository.
[Video workshop](../shared/video-production/workshop/00_START_HERE.md) · [System Design Video](../skills/system-design-video/SKILL.md) · [Archived workflow](../tools/system-design-video/legacy-workflow.md)

## Behavioral evaluation

Use the behavioral scenarios for changes to routing, authorization, or model
behavior. [Behavioral scenarios](../tests/behavioral/README.md)

## Prevent catalog drift

Run `python scripts/build-docs.py` after changing a skill name or UI summary.

## Maintain visuals

Check both color schemes and a narrow viewport after changing the README visuals.
Supply alt text and include essential diagram information in the surrounding prose.
[Generation prompts](assets/skill-lifecycle-prompts.txt) · [Editable mobile asset](assets/skill-lifecycle-mobile.svg)
