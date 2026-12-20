# Helper model catalog

Catalog version **1.5**. The current Go table uses the Artificial Analysis Intelligence Index v5.1. The historical snapshot uses v5.0.2 and reflects the OpenCode 2.4.5 catalog and online sources checked on **2026-12-04**. Check each job for fit and verify the result independently. [Leaderboard](https://artificialanalysis.ai/leaderboards/models) · [Index methodology](https://artificialanalysis.ai/methodology/intelligence-benchmarking)

## Capability floor

Classify each bounded job by the reasoning it requires after scoping it. Use the highest applicable level.

| Level | Job characteristics | Default minimum index score |
| --- | --- | ---: |
| Basic | Clear instructions, a familiar operation, and a direct check. Examples include an exact lookup or a mechanical edit. | 25 |
| Involved | Several dependent steps, local ambiguity, or a bounded change that needs reasoning about side effects. | 30 |
| Difficult | Competing hypotheses, cross-component dependencies, or subtle failures that a focused check could miss. | 40 |

For specialized jobs, specify what success on a relevant evaluation looks like before selecting a model. For example, use FrontierCode-AA 2.0 results for repository changes or Terminal-Bench 4.0 results for terminal work, with a comparable setup. When the composite score is a poor fit or unavailable, use a predeclared task-specific pass standard commensurate with the level. Use evidence for the same model release and relevant effort and setup, such as published results or independently checked outcomes from comparable jobs. Keep that standard through fallback. Recalibrate the thresholds if the index or version changes. [Benchmark definitions](https://artificialanalysis.ai/methodology/intelligence-benchmarking)

The [task routing rules](../SKILL.md#dispatch) set the starting model. A score above a minimum never qualifies a cheaper model for a job assigned to a stronger one. Use the highest applicable task type.

## Free routes

On 2026-12-20, the [OpenCode catalog](https://opencode.ai/inference/v1/models) listed both routes with tools, `high` and `max` effort, and zero input, output and cache-read prices. Neither lists a separate cache-write rate. Both [free offers](https://opencode.ai/docs/console/models/#free-models) are temporary. Check current pricing, regional eligibility and [privacy terms](https://opencode.ai/docs/console/models/#privacy) before sending any data.

| Starting task | Route | Release | Context / output tokens | Provider data terms |
| --- | --- | --- | --- | --- |
| Routine | `opencode/muse-ember-1.1-free` | Meta Muse Ember 1.1 | 1,048,576 / 270,000 | Limited regions, 30-day retention, no training |
| Complex implementation or independent review | `opencode/deepseek-v4.1-flash-free` | DeepSeek V4.1 Flash 1214 | 200,000 / 32,000 | Zero retention, no training |

Skip Muse Free if the job requires zero retention. When a free route is unavailable, check its Go equivalent under the same data and capability constraints before moving to a stronger family. The free and Go routes map to the same two model releases. Use release-level scores only at the matching effort. The timings below measure Go sessions only.

## Go routing evidence · 2026-12-20

On 2026-12-20, each standard Go route ran four tasks at `max` in OpenCode 2.4.5 on Windows. The tasks covered a retry fix, an event ordering review, a caption validator and a multi-file report generator. All 12 submissions passed the initial functional checks. The totals include execution, automated verification and requested cleanup. One run per task cannot establish general reliability or guarantee completion within a deadline.

| Route | Preferred work | Total time | Follow-ups | AA v5.1 at max |
| --- | --- | ---: | ---: | ---: |
| `opencode-go/muse-ember-1.1` | Everyday work | 142 s | 1 for duplicate CLI and validation logic | [37](https://artificialanalysis.ai/models/muse-ember-1-1) |
| `opencode-go/deepseek-v4.1-flash` (1214) | Complex implementation and review | 408 s | 0 | [38](https://artificialanalysis.ai/models/deepseek-v4-1-flash) |
| `opencode-go/minimax-m4` | Difficult reasoning and escalation | 990 s | 0 | [43](https://artificialanalysis.ai/models/minimax-m4) |

Use these results for comparable tasks. The longest measured tasks took about 73 seconds for Muse including cleanup, 153 for DeepSeek and 403 for M4. The orchestration budgets of 150, 180 and 480 seconds allow for these observations. The 480-second native budget is a policy choice. No native latency was measured. Split oversized jobs before dispatch. Treat the index thresholds as provisional on v5.1 and keep the current scores separate from historical v5.0.2 scores.

## Historical route snapshot

OpenCode's provider catalog maps the route IDs below to the benchmarked releases. The CLI snapshot supplies the supported effort variants shown. Listed variants omit lower efforts for brevity. The score applies to the stated benchmark effort. A row with unspecified or unavailable effort is a lead and needs job-specific evidence for the actual configuration before automatic routing. Verify eligibility and authorization separately for each route. An explicit user pin uses the pin rules in the skill. [Console route mapping](https://models.opencode.ai/providers/opencode/) · [Go route mapping](https://models.opencode.ai/providers/opencode-go/)

| OpenCode route | Cost class | CLI efforts | v5.0.2 benchmark evidence |
| --- | --- | --- | --- |
| `opencode/deepseek-v4.1-flash-free` | Free | `high`, `max` | DeepSeek V4.1 Flash, release **1017**: 29 at `high` and 32 at `max`. Release 1017 no longer applies to the current alias. [Benchmark](https://artificialanalysis.ai/models/deepseek-v4-1-flash-1017) |
| `opencode/inkling-2-small-free` | Free | Route absent from the checked runtime | Inkling 2 Small, 31 at unspecified effort. [Benchmark](https://artificialanalysis.ai/models/inkling-2-small) |
| `opencode/mimo-v2.6-flash-free` | Free | None listed | MiMo V2.6 Flash, 27 at unspecified effort. The route lacks a listed variant meeting Little Helper's free effort floor. [Leaderboard](https://artificialanalysis.ai/leaderboards/models) |
| `opencode-go/minimax-m4` | Go subscription | `high`, `xhigh`, `max` | MiniMax M4, 47 at `max`. No `xhigh` score is published. The first answer token took 57 s at `max` on benchmark tasks. [Benchmark](https://artificialanalysis.ai/models/minimax-m4) |
| `opencode-go/step-5` | Go subscription | None listed | Step 5, 40 at its only configuration. The first answer token took 27 s. [Benchmark](https://artificialanalysis.ai/models/step-5) |
| `opencode-go/qwen4-max` | Go subscription | `high`, `xhigh` | Qwen4 Max, 43 at `xhigh`. The first answer token took 59 s. [Benchmark](https://artificialanalysis.ai/models/qwen4-max) |
| `opencode-go/glm-5.4` | Go subscription | `high`, `max` | GLM-5.4, 42 at `max`. The first answer token took 30 s. [Benchmark](https://artificialanalysis.ai/models/glm-5-4) |
| `opencode-go/hy4` | Go subscription | `high` | Tencent Hy4, 35. Artificial Analysis lists no effort for its score. Open weights under the Tencent Hy License. The first answer token took 85 s. [Benchmark](https://artificialanalysis.ai/models/tencent-hy4) |
| `opencode-go/hy4-flash` | Go subscription | `high` | Tencent Hy4 Flash, 24 at `high`, below the basic floor. The first answer token took 24 s. [Benchmark](https://artificialanalysis.ai/models/tencent-hy4-flash) |
| `opencode-go/muse-spark-1.3-contributor` | Go subscription | `xhigh` | Muse Spark 1.3, 37 at `max`. No `xhigh` score is published, and Artificial Analysis now marks the release deprecated in favor of Muse Wonder, which this route does not serve. [Benchmark](https://artificialanalysis.ai/models/muse-spark-1-3) |

Artificial Analysis scores only one effort for most releases, so a score at another effort is unknown rather than equal to the listed value. The `opencode-go/glm-5.3` route from catalog 1.1 is absent from the 2026-12-04 catalog, and Artificial Analysis marks GLM-5.3 deprecated.

The historical free routes above do not determine current eligibility or priority. Use the [free routes](#free-routes) list and verify the live catalog.

Exclude `opencode-go/kimi-k3.1-pro` and `opencode-go/gemini-4-argon` from dispatch to preserve included Go usage.

## Native Codex benchmark evidence

These scores apply only to the measured versions. For new assignments, check the latest available version of each family separately.

| Native model | `high` | `xhigh` | `max` |
| --- | ---: | ---: | ---: |
| [GPT-6.2 Sol](https://artificialanalysis.ai/models/gpt-6-2-sol) | 55 | 56 | 57 |
| [GPT-6.2 Astra](https://artificialanalysis.ai/models/gpt-6-2-astra) | 60 | 62 | 62 |

These are v5.0.2 scores for the published benchmark configurations. Verify the host's exact model and effort before applying them to native dispatch.

Use the snapshot for shortlisting. Before dispatch, verify the current route, alias-to-release mapping, effort, tools, limits, availability, regional eligibility, and terms for the job's data. Confirm applicable input, output, and cache charges. Some free offers expire or have training, retention, or regional conditions. Muse Spark Contributor permits training on prompts and completions. An enabled route still requires authorization for paid usage. [Console pricing, free offers, and privacy](https://opencode.ai/docs/console/models/#pricing) · [Go limits and privacy](https://opencode.ai/docs/console/go/#privacy)

Paid Go models share the included 5-hour, weekly, and monthly limits, with usage weighted by model. Go subscription rows are subject to live included-only billing and availability checks. Use provider confirmation or a known reset to clear an availability failure. A catalog entry supplies route metadata only. For the latest available Sol or Astra, verify the exact model and effort on the Pro-authenticated Codex host and use evidence for that configuration against the same capability floor. [OpenCode Go usage limits](https://opencode.ai/docs/console/go/#usage-limits) · [Extra Usage](https://opencode.ai/docs/console/go/#usage-beyond-limits)

Reuse catalog evidence while it fits the job and runtime. When an alias changes, an effort is missing, or a route is deprecated or no longer available, verify only the affected routes and compare results from the same benchmark version. Treat new or conflicting mappings as unknown until resolved. Keep source, checked date, benchmark version, release, route, and effort with any new result. Published benchmark latency reflects its own tasks and provider setup. Use evidence from comparable bounded jobs when available to judge the applicable packet deadline.
