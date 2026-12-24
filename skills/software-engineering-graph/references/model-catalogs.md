# Model catalogs

## Present, adjust, approve

The graph recommends assignments; it does not require its preferred models. Select the actual
harness catalog: `codex` (default Sol/Muse preference), `codex-astra` (explicit Astra preference),
`claude`, or `cursor`. Both Codex catalogs use revision 13.
Claude uses revision 5 and
Cursor uses revision 5. Verify the selected pair against the host's current exposed capabilities; catalog
entries do not establish account access.

For each Sol or Astra recommendation, resolve the highest numeric version that supports
the requested effort in the active host listing. Resolve the two families independently.
The planner reads `models_cache.json` under `CODEX_HOME` (default `~/.codex`). Without a
cache it can only suggest bundled versions. Before initialization and approval, compare
each recommendation with the newest compatible version in the live listing. Refresh a
missing or stale cache and repeat the preview if they differ. If you cannot verify the
selection, stop. Use exact IDs for overrides, approvals and dispatch.
Reconstruct existing plans from their recorded options. Never upgrade an approved assignment.

On Claude, assignments name the family: `opus` or `sonnet`. Claude Code resolves the name to its
current version at dispatch, so a new release needs no catalog update. Approval covers the family
and effort. Tell the user this when presenting the plan, and report the exact version when the host
exposes it.

| Catalog | Impact, naming, testing | Design, implementation, other reviews | Direct helpers and publication | External economy option |
| --- | --- | --- | --- | --- |
| codex | Muse Spark 1.3 / xhigh | latest available Sol / xhigh | latest available Sol / low | Muse Spark 1.3 / xhigh |

The explicit `codex-astra` catalog retains Sol `low` for impact mapping, naming,
helpers and publication, Astra `medium` for core roles and testing, and Astra `high` for review.
Claude uses the latest Sonnet at `low` for impact mapping, naming, helpers and publication,
and the latest Opus at `medium` for core roles, testing and review. Raise a review to `high` with an
override when it supports a critical decision. Cursor retains
Gemini 3.8 Flash `low` and Grok 4.7 `medium`/`high` for the same respective groups.

For either Codex catalog, the preview also offers `opencode-go/muse-spark-1.3-contributor`
at `xhigh` as an external economy option. It is selectable at `minimal`, `low`, `medium`,
`high`, or `xhigh` for graph nodes. A Muse
selection is bound to `dispatch_runtime: opencode-cli`; follow the
[OpenCode dispatch procedure](opencode-dispatch.md), not a native Codex agent launch.
This does not add Muse to separately approved conditional reviewer fan-out.
Direct reusable helpers use a separate register and cannot select Muse in this revision.

Revision 10 adds native `gpt-6.1-terra` at `low`, `medium`, `high`, `xhigh`, `max`, and
`ultra` on both Codex catalogs. These pairs are observed native host settings. Catalog
acceptance does not establish account availability, API support, live worker success,
quality, or savings. Terra dispatch uses the unsuffixed `gpt-6.1-terra` ID without an
external runtime marker. Recommendations remain unchanged; Terra has no conditional
reviewer fan-out weight. Direct helpers still require a separately bound allowance and
verified host capabilities.

In catalogs before Codex revision 11 and on other hosts, core roles include Tech Lead, Senior Engineer, and Test Engineer. Architect, clean-code and
clean-architecture and bug-hunter reviewers, Security Reviewer, and Release Operations Reviewer receive the review suggestion.
The naming-only reviewer receives the economy helper suggestion while remaining a mandatory review gate. Other advisory
and specialist nodes start with the core suggestion. Supervisor recommendation uses the review
suggestion; publication starts with the helper suggestion. Consolidation remains in the primary
thread. These task-adjustable defaults are user preferences, not evaluated quality/cost claims.
Codex revisions 11 through 13 assign Muse `xhigh` to impact mapping, naming review, and the
independent Test Engineer. Historical research nodes also use that default.
For the other workers, simplification and the Supervisor recommendation, revisions
11 and 12 used a fixed Sol release at `xhigh`. Keep the exact IDs in approved plans.
Revision 13 selects the latest compatible Sol at `xhigh` for those roles and
at `low` for publication and direct helpers. In both revision 13 Codex catalogs,
the preview includes `economy_fanout_option` when a compatible Sol model supports
`low`. Bind the helper pair separately in the allowance. Graph overrides do not change it.

Before initialization, present the actual execution sequence and relevant/conditional roles,
each model and effort, helper allowance, alternatives, assumptions, and availability gaps.
With `design_workflow_version: 1`, skip the two `design_research_*` entries marked
`legacy research workflow only` in the operational summary and host availability checks. They
remain in the approved canonical plan. Historical plans keep their original research checks.
Verify the bound pair for each dispatch.
Invite changes and show the revised plan before approval. Use this optional field in task-brief
v2/v3 to record selections (node keys, not role-profile names):

New delivery plans list `code_reviewer`, `code_reviewer_architecture`, `code_reviewer_naming`, and
`code_reviewer_bug_hunter` as four mandatory assignments sharing the `code_reviewer` profile.
Each can have its own override. Bug hunting requires `review-bugbot` on Cursor, `review-agent`
on Codex, or the separately installed `bug-hunter-review` on Claude.
Verify the selected skill source; skill selection does not change the approved model or effort.
The naming default is Muse Spark 1.3 / xhigh on Codex revisions 11 through 13,
the latest compatible Sol / low on `codex-astra` revision 13, the latest Sonnet / low
on Claude, and Gemini 3.8 Flash / low on Cursor.
The other three retain the review recommendation.
Present all four focuses, models, and efforts
before approval. The panel version and assignments enter the plan digest. Historical plans without
`code_review_panel_version` retain their recorded single-reviewer assignment.

New delivery plans separately bind `simplification_review_version: 1` and
`simplification_assignment`, using the host's review recommendation. Override its pair with
`model_overrides.simplification_assignment` in task/plan v2 or v3. This read-only pass reuses the
Code Reviewer profile before the panel; it is not a graph node or conditional fan-out member.
Present its exact pair before approval. Historical plans without the marker and non-delivery
plans do not gain this dispatch. See [Simplification review](simplification-review.md).

For Sol and Astra overrides, copy the exact model ID and supported effort from the
current preview. Omit an override to use the recommended pair.

Unknown nodes, malformed selections, inherited
worker models, unsupported harness/model/effort pairs, and cross-provider mismatches are rejected.
Muse is the one explicit cross-provider exception in Codex catalog revisions 9 through 13. It cannot be the
Supervisor recommendation because the CLI cannot switch the primary thread.
The preview lists `model_options` for deliberate selection. The supported set is separate from
the recommendation matrix, so Astra, Sol, and GPT-6 Luna remain selectable without changing
the default Sol/Muse recommendations. Cursor also offers Gemini, Composer, Sonnet, Opus, and Fable
alternatives. Claude offers `sonnet` and `opus`. Every GPT-5.6 variant is retired for new
selections, allowances, conditional review requests, and native launches, even when a runtime exposes it.
The frozen legacy matrix is not a fallback around retirement. Do not map an effort the
selected model does not expose: Grok 4.7 stops
at xhigh; Gemini 3.8 Flash stops at high. New families require a reviewed catalog update.

With the runtime-home policy loaded:

```text
python <skill>/scripts/graphctl.py --repo <repo> plan --run-id <id> --task-brief <path> --host cursor
```

This performs bounded input validation and returns the unsigned-for-approval candidate plan without
creating state or dispatching agents. Edit the uninitialized task brief and repeat this preview
until selections are settled. Then initialize with the same brief/host/size and approve the exact
returned digest. Approval covers every possible assignment, including conditional roles.
Policyless planning stays conversational; this command does not bypass missing or invalid policy.

The brief is immutable immediately after initialization, even while approval is pending.
Changing selections then requires a new run and approval. Never edit stored task/plan JSON or
reset consumed budgets to obtain another retry. An unavailable selected model blocks only that
dispatch while the Supervisor proposes an alternative for approval. Never silently substitute.
Approval establishes permission, not runtime capability.

<a name="gpt-62-pilot"></a>

## Native family routing preset

When the user chooses native family routing, resolve each family below to its latest compatible ID
for each assignment before approval. Honor explicit user selections. For other roles, start
with the demanding criteria. Use the demanding pair when the assignment depends on uncertain
premises, spans interacting boundaries, or makes consequential errors hard to detect. For
remaining assignments with clear scope and acceptance checks, use the routine pair. A demanding
design can use Astra for the Tech Lead and Sol at medium effort for a narrow naming review
on the same plan.

| Assignment keys | Routine work | Demanding work | Selection criteria |
| --- | --- | --- | --- |
| `impact_mapper`, `supervisor_recommendation` | `Sol` / `high` | `Sol` / `xhigh` | Routing or consolidation depends on conflicting evidence or interacting risks. |
| `tech_lead`, `architect` | `Sol` / `high` | `Astra` / `xhigh` | The design has unresolved decisions across components or consequential tradeoffs. |
| `senior_engineer`, `code_reviewer`, `code_reviewer_architecture`, `code_reviewer_bug_hunter` | `Sol` / `high` | `Sol` / `xhigh` | Implementation or review depends on subtle state, contracts, or hard-to-detect regressions. |
| `test_engineer` | `Sol` / `high` | `Sol` / `xhigh` | Validation must distinguish subtle failures across states or integrations. |
| `code_reviewer_naming`, `simplification_assignment` | `Sol` / `medium` | `Sol` / `high` | Naming spans domain concepts or simplification requires tracing behavior across callers. |
| `advisory_reviewer` | `Sol` / `medium` | `Astra` / `xhigh` | A diagnosis must reconcile competing explanations across boundaries. |
| `security_reviewer`, `release_operations_reviewer` | `Sol` / `high` | `Sol` / `xhigh` | The review covers critical paths or uncertain control or rollout behavior. |
| `audio_realtime_specialist`, `ios_platform_specialist` | `Sol` / `high` | `Sol` / `xhigh` | Timing, lifecycle, or platform interactions are difficult to verify. |
| `publication_assignment` | `Sol` / `low` | `Sol` / `low` | Resolve judgment calls before handing off the bounded publication task. |

Put each selected pair in `model_overrides` in the v2 or v3 task brief. Cover every
role that could dispatch, including the advisory reviewer for an advisory route and all
specialists the Impact Mapper could activate after approval. Use the demanding pair for
a potential specialist whose review scope is still uncertain. Include
`simplification_assignment` only for `request_mode: "delivery"`. Omit it for advisory
and design-only briefs.

Set the Supervisor pair on the primary thread. Verify exact host support and preview all
operational pairs. Report unavailable pairs and propose alternatives for approval.
Obtain approval of the plan digest before dispatch.

For eligible bounded direct helpers, select the latest available Sol / `low` through the separately
bound helper allowance. Optional conditional reviewer fan-out requires a separate request
and eligibility under its model and weight table. Follow the delivery plan's separate
simplification pass, four independent reviews, independent testing, and approval and repair limits.

To evaluate the design workflow, compare matched cases on the same repository snapshot, scope,
route, model and effort for corresponding roles, and validation commands. Compare the historical
research-pair workflow with direct Tech Lead research. Record end-to-end elapsed wall time,
available token usage, missed assumptions, and ensuing rework. Record actual billed cost when
available. Otherwise report a labeled estimate from per-model usage and rates with an as-of date.
Mark cost unavailable if the usage or rates needed for an estimate are missing. Record the
historical pair's separate assignments as part
of that workflow. New production runs use direct design. Use an isolated evaluation harness to
reconstruct a legacy-topology comparison plan with the same catalog. Keep any plan creation and
live dispatch subject to independent approval. The catalog change supplies no measured savings.

Official model references: [GPT-6.2 Astra and Sol announcement](https://openai.com/index/introducing-gpt-6-2-astra-sol/)
and [model documentation](https://learn.chatgpt.com/docs/models).

## Helpers and native roles

Prepare the [helper allowance](economy-helpers.md) using the preview's `helper_recommendation`
or an explicitly selected supported alternative. The allowance is separately hash-bound; a graph
node override does not rewrite it. Actual helper dispatch still requires exact observed availability,
host capability checks, scope, budgets, reservation, and settlement.

Codex TOMLs are installation defaults, not requirements on every harness. Claude and Cursor use
their native subagent configuration or a supported fresh-agent mechanism with the same role
contract and the approved model/effort. A pinned native role must not override the approved
selection. Do not claim that catalog support installs native roles or proves live delegation.
The native Impact Mapper and Test Engineer TOMLs cannot select the external Muse model.
Their standalone Sol recommendations are not fallbacks for approved Muse graph assignments.

## Historical compatibility

Revision 12 added explicit Sol and Astra options on Codex. Revision 13 records the visible
family options in new Codex and Codex-Astra plans. Earlier plans keep their original IDs.

The original HOST_MATRIX is frozen. Missing revisions preserve the historical class/size matrix;
explicit Claude revision 1 and Codex/Astra/Cursor revision 2 reconstruct their exact old defaults.
Codex revisions 3 through 7 and Cursor revision 3 retain their original recommendations,
model options, bytes, digests, and approvals as historical records.
Revision 6 recommends Astra or GPT-6 Sol at medium effort for helpers and fixed research,
and exposes GPT-6 Luna / max as an economy fanout option. Revision 7 upgrades the explicit
Codex recommendation to GPT-6.1 Sol and adds it as a selectable option in both Codex catalogs.
Revision 7 retains its Astra helper recommendation and Luna economy option.
Revision 8 changes Codex helpers/research/publication/economy fanout to GPT-6.1 Sol low and
removes GPT-5.6 options. Cursor revision 4 removes its GPT-5.6 Sol option without changing
recommendations; Claude revision 3 is unchanged. Revision 9 adds the optional OpenCode Muse
pair and dispatch metadata without changing default recommendations. Revision 8 plans reconstruct
without Muse or the new metadata. Older engines reject unsupported revisions.
Revision 10 adds the six native Terra efforts while preserving revision 9 options, plan
bytes, digests, approvals, and Muse routing. Revision 9 and earlier reject Terra selections.
Codex revision 11 makes `codex` the default catalog, assigns Muse `xhigh` to impact mapping,
both fixed research roles, naming review, and testing, and uses Sol `xhigh` for design,
implementation and other reviews. It preserves revision 10 options and earlier plan bytes,
digests, approvals, and dispatch routes. The explicit Astra catalog stays at revision 10.
Claude revision 4 upgrades recommendations to Sonnet 5.5 and Opus 5.5. Cursor revision 5 adds
both as explicit alternatives while retaining its recommendations. Earlier Claude and Cursor
plans retain their options, assignments, and digests.
Claude revision 5 replaces exact versions with the family names `sonnet` and `opus`, lowers the
review recommendation from `high` to `medium`, and no longer offers Fable. Revision 4 plans retain their options, assignments, and digests.
Conditional reviewer fan-out with `opus` or Opus 5.5 supports high/xhigh/max at weights 3/4/5.
The runtime-home policy holds those assignments and is not tied to a host or catalog revision, so
an exact Opus ID there still enters a new Claude plan. Prefer `opus` in policies used with Claude.
Conditional reviewer fan-out also permits GPT-6.1 Sol at high/xhigh/max with the existing
3/4/5 dispatch weights. Its assignments remain separately selected in the runtime-home policy,
not through graph-node overrides. Old policy records and completed fanout requests remain
auditable; new plans and fanout requests reject retired selections. Historical core envelopes
also remain reconstructable because the ledger does not execute model calls. The Supervisor
must refuse new GPT-5.6 launches under any historical plan and obtain a separately approved
current supported plan. Never silently upgrade approved records.

## Speed and cost preference

Request Standard speed for new agents. The native spawn interface has no speed selector, so
inherit configured speed and report `standard unverified/unavailable`. Do not invent `service_tier`
or claim a model choice verifies speed. Fast is not preferred: it consumes 2.5 times included
usage or twice paid credits, which is not a claim about generated-token count.
Fast may be selected when the user explicitly requests it during planning. Record that choice
in the human-approved plan and apply it only through a supported host setting. When native spawn
has no selector, report `fast unverified/unavailable` and inherited speed; do not silently change it.
Check current rates for the exact versions in the plan. Family recommendations alone
do not establish savings or quality. See the official
[Codex pricing](https://developers.openai.com/codex/pricing/) and
[API pricing](https://developers.openai.com/api/docs/pricing).

## Source and evaluation scope

The Claude Code agent tool was observed on December 23, 2026 to accept the family names `opus` and
`sonnet`. The [Claude effort](https://platform.claude.com/docs/en/build-with-claude/effort) page lists
low/medium/high/xhigh/max for the current models in both families and advises retesting effort after
an upgrade. The `medium` review default is a user preference. These efforts have not been measured on newer models.
Verify native Claude account access for the selected pair before dispatch.

Claude 5.5 IDs and low/medium/high/xhigh/max variants were observed October 5, 2026 in
`opencode models opencode --verbose`. Use those exact IDs only
for Cursor selections, stored Claude revision 4 plans and conditional reviewer fan-out. This observation does not establish native Claude or Cursor account access;
verify the exact selected pair on that host before dispatch.

GPT-6.1 Sol guidance checked October 3, 2026:
[OpenAI GPT-6.1 Sol](https://developers.openai.com/api/docs/models/gpt-6.1-sol) and
[Codex and ChatGPT Work models](https://learn.chatgpt.com/docs/models).
That release used `gpt-6.1-sol`. Its API reasoning efforts are low, medium (default), high,
xhigh, and max. The native spawn tool may expose additional efforts; verify that specific
interface before dispatch rather than assuming API and host controls are identical.
That guidance described near-Astra performance at lower cost for that release.
Recheck pricing and task performance for the selected versions.
Availability depends on plan, client, rollout, and workspace settings. Retain supported GPT-6
alternatives for explicit selections; never replace an approved assignment automatically.

Selection guidance checked September 23, 2026:
[OpenAI models](https://developers.openai.com/api/docs/models),
[OpenAI pricing](https://developers.openai.com/api/docs/pricing),
[Artificial Analysis GPT-6 Luna max versus xhigh](https://artificialanalysis.ai/models/comparisons/gpt-6-luna-vs-gpt-6-luna-xhigh),
[Claude models](https://platform.claude.com/docs/en/models/overview),
[Claude effort](https://platform.claude.com/docs/en/build-with-claude/effort),
[Cursor Grok 4.7](https://cursor.com/docs/models/grok-4-7),
[Cursor Gemini 3.8 Flash](https://prod.cursor.com/docs/models/gemini-3-8-flash),
[Cursor subagent selection](https://prod.cursor.com/help/models-and-usage/available-models).
Native dispatch interfaces may expose model IDs and effort separately; do not invent suffixed aliases.

Historical September pricing guidance recorded lower listed GPT-6 Sol/Luna per-token prices
than their GPT-5.6 predecessors. Artificial Analysis reports stronger
benchmark results for GPT-6 Luna max than xhigh, with greater latency and token use. These are
configured recommendations.
Deterministic tests establish selection, binding, and compatibility, not model quality or live
Claude/Cursor operation. Use the authorized disposable
[behavioral evaluations](behavioral-evaluations.md) before claiming cross-harness execution,
savings, or reliability. Report unavailable telemetry rather than estimating it.
