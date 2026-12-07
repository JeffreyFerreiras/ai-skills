# Architecture, discovery, and synchronization

For people installing or maintaining this library. [Back to the README](../README.md).

## One source, separate installations

`skills/` is the maintained source. An installed profile holds the copy an agent discovers. Updating the source does not update an already installed copy or prove that a running session has loaded it.

```mermaid
flowchart TD
    accTitle: Skill maintenance and use
    accDescr: Validate canonical skill folders, sync intended profiles, discover metadata, load instructions for a matching request, and evaluate actions to refine the source.
    source["Canonical skills/"] --> checks["Structural checks and helper tests"]
    checks --> profiles["Explicit profile sync"]
    profiles --> discovery["Host discovers names and descriptions"]
    request["User request"] --> selection["Agent selects a skill"]
    discovery --> selection
    selection --> instructions["Load SKILL.md"]
    instructions --> resources["Use relevant references, scripts, assets"]
    resources --> result["Actions and artifacts"]
    result --> evaluation["Isolated behavioral evaluation"]
    evaluation -. "refine" .-> source
```

The [Agent Skills specification](https://agentskills.io/specification) defines the
portable package. The repository's [skill validator](../skills/skill-doctor/SKILL.md)
checks its local conventions.

## Source ownership

`sync-agents-md` copies the portable instructions to authorized targets.
[Portable source](../shared/agent-instructions/portable.md)
The [graph migration record](migrations/software-engineering-graph-20260906.md)
preserves its prior source and installation history.

## Discovery and profiles

These are supported locations documented by the respective hosts, checked on 2026-09-26. They are not a claim that every workflow runs unchanged in every host.

| Host | Relevant discovery locations | Practical boundary |
| --- | --- | --- |
| [Codex](https://learn.chatgpt.com/docs/build-skills) | `~/.agents/skills/` for shared user skills; `.agents/skills/` for project skills | This library uses profile installation. Codex UI metadata does not provide missing tools or permissions. |
| [Cursor](https://cursor.com/docs/skills) | `~/.agents/skills/` and `~/.cursor/skills/` locally; `.agents/skills/` and `.cursor/skills/` in projects | Personal Cloud sync covers `~/.cursor/skills/`, not `~/.agents/skills/`. Remote availability requires separate setup. |
| [Claude Code](https://code.claude.com/docs/en/skills) | `~/.claude/skills/` personally; `.claude/skills/` in projects | Local personal skills do not automatically reach cloud sessions. Use Claude's supported account or project distribution. |
| [VS Code/Copilot](https://code.visualstudio.com/docs/agent-customization/agent-skills) | Personal `~/.agents/skills/`, `~/.claude/skills/`, `~/.copilot/skills/`; corresponding supported project roots | Current versions support the shared root directly. `doctor-vscode` inspects legacy Local-agent flags, not current harness discovery. |

The canonical `skills/` directory is source storage, not a promise of automatic host discovery. For Codex and local Cursor, install shared skills once in `~/.agents/skills`; keep Cursor-only skills separate. Invocation syntax differs: Codex supports `$skill-name`, while Claude Code and Cursor expose skills through their own command interfaces. Refer to the host documentation above.

Use [profile sync](../skills/sync-agent-skills/SKILL.md) for authorized
installation and the [Codex discovery procedure](../skills/sync-agent-skills/references/codex-discovery.md)
to check live host selection.

## Optional project discovery copy

This checkout intentionally has no `.cursor/skills/` or `.agents/skills/` mirror. The former committed Cursor copy duplicated the canonical tree. Profile-only synchronization must not restore it.

Use `scripts/sync-discovery.py` only for explicitly requested project mirrors.

## Ordinary workflows and orchestration

The [skill catalog](../README.md#skill-catalog) lists ordinary capabilities.
The host supplies model dispatch for [graph delivery](../skills/software-engineering-graph/README.md).

## Portability stops at capabilities

A shared `SKILL.md` format does not standardize SSH access, document renderers, model availability, subagent tools, account permissions, or cloud distribution. `andromeda-ssh` intentionally targets one host; `word-documents` has rendering requirements; delegation skills require host support.

Plugins can package skills with other host extensions, but this repository is a skill library, not an installable cross-host plugin bundle. Do not infer marketplace support from the portable file format. See the [Vercel skills overview](https://vercel.com/blog/agent-skills-explained-an-faq) and each host's documentation for distribution options.
