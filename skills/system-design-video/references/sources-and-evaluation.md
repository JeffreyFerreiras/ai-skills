# Sources and evaluation

This package contains original instructions and a small standard-library
contract checker. It does not vendor the repositories below. Inspect current
versions and licenses before incorporating their code. Pin chosen runtime
versions in each video project rather than assuming an upstream default.

## Research used for this workflow

Sources inspected on 2026-10-10:

| Source | Method used here |
| --- | --- |
| [Anthropic explainer quickstart](https://github.com/anthropics/skills/blob/main/skills/claude-api/shared/managed-agents-quickstarts/explainer-video-maker.md) | Shared visual style, scene rendering, still review, and final assembly. This public Managed Agents template explicitly selects Opus 5.5; it is not evidence of a hidden/default model skill and has no spoken-narration stage. |
| [Official Remotion skills](https://github.com/remotion-dev/skills) | Frame-driven animation, media, typography, and caption guidance. |
| [Diagram Kit](https://github.com/Allen-Saji/diagram-kit/blob/main/SKILL.md) | Architecture model before styling; consistent IDs and relationships; separate semantic and geometry checks. |
| [HyperFrames faceless-explainer](https://github.com/heygen-com/hyperframes/blob/main/skills/faceless-explainer/SKILL.md) | Teaching storyboard, actual-audio timing, composition, and visual review. |
| [Aaryan video-production](https://github.com/Aaryan-Kapoor/video-production-skill/blob/main/skills/video-production/SKILL.md) | Source-grounded educational scripts and segmented local narration for multi-minute lessons. |
| [mhuot explainer-video](https://github.com/mhuot/explainer-video-skill/blob/main/skills/explainer-video/SKILL.md) | Measured narration before timeline construction; inspect snapshots and exported audio. |
| [Animated SVG](https://github.com/omkamal/animated-diagrams-skill/blob/main/SKILL.md) | Directed message movement, SRT-driven reveals, and checks around cue boundaries. |
| [Manim Video Lab](https://github.com/ApliroAI/manim-video-lab/blob/main/SKILL.md) | Algorithm/state choreography and render review. |
| [FFmpeg skill](https://github.com/kajisho5/ffmpeg-skill/blob/main/SKILL.md) | Separate final media checks and visual contact sheets. |

The cache-aside example cites Microsoft's
[Cache-Aside pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside).
Its topology, keys, values, and editorial timings are explicitly illustrative.
The source supports the read-miss-fill path and its consistency tradeoff, not
the performance of any particular deployment.

## Lessons carried over from PR #32

The [produce-explainer-video work in PR #32](https://github.com/JeffreyFerreiras/ai-skills/pull/32),
inspected on 2026-10-11 at commit
`6d41e36f56b11cf1867517b6eb32e4480208e922`, informed the sample-first sequence,
bounded review evidence, source checkpoints, visual reference comparisons,
encoded loudness/sync checks, and continuous-file delivery rules here.

These are self-contained adaptations, not a dependency on that unmerged skill.
Its helper code is not bundled. PR #32 is closed unmerged and is not an execution
dependency. This skill defaults to vertical 9:16 lessons. Preserve explicit renderer,
voice, format, style, and authorized
review resources selected for the current system-design lesson. Its passing
tests and sample renders are not validation evidence for this package.

## Verified production guidance refreshed on 2026-10-12

The current production guide informed the contextual opening and ordered learning
preview, native adaptive prosody, original synthetic-reference conditioning,
MOSS preference with Qwen fallback, configurable model storage, dedicated visual
review per scene, and continuous HQ plus compact full-length 1080p delivery.
Private episode history, storage IDs, and machine-specific absolute paths are
excluded. These portable defaults yield to the current brief and approved assets;
they do not authorize old-video rerenders, model migration, or publication.

[Local narration](local-narration.md) records the tested runtime, staged GPU
measurements, generation/decode scope, listening preference, and official model
and codec sources. Recorded production observations were not re-benchmarked by
this documentation update. Qwen has no new comparative latency result here.

The verified production guide also supplies the independent voice-consistency
gate and the continuous-take, sentence-pause, and
cinematic-reference lessons. The recorded short-take timing is a case study;
configurable gap examples are not universal cadence requirements. Cinematic
motion samples are authorized experiments awaiting their own feedback, not
validated assets. No new synthesis or motion sample was produced by this skill
documentation update.

The 2026-10-13 guide refresh adds hook development before final narration,
fresh-context logical scene review, and the accepted original hand-drawn
layered-depth transition treatment. Review reference and candidate motion through
actual temporal evidence; single frames cannot establish animation or integration
quality. Keep style acceptance, voiced integration, final acceptance, and measured
audience retention separate. A later explicit copy preference excludes em dashes
from user-facing text. No new hook render or scene integration is certified by
this documentation change.

The later explicit clarification makes the hook spoken for narrated videos:
a captivating question, punchy phrase, or defensible claim must be present in the first seconds of the
actual encoded audio. An animated cover or visual question only supports it.
This supersedes the guide's earlier visual-only option; preserve unaffected body
audio when making an authorized spoken addition, and retain silent-video overrides.

The [hook rubric](hook-development.md#sourced-hook-rubric) links official TikTok
advertising sources and separates their timing/structure advice from this
workflow's mandatory speech, voice preservation, roadmap, and review gates.
The linked SageMaker source grounds the response-isolation example, not a
universal zero-risk claim. Audience retention remains unmeasured by these checks.

## Video loop provenance

The built-in video loop adapts the canonical
[generic-loop protocol](https://github.com/JeffreyFerreiras/ai-skills/blob/403e40c89bee5792181a3df4a648ea1a840af67e/skills/generic-loop/SKILL.md),
inspected from the remote default branch on 2026-10-15. It carries forward frozen
plans, one bound Writer, settled writes, exact candidate manifests/digests,
ordered validation, fresh Reviewers, explicit decisions/finding lifecycles, and
durable recovery/dispatch reconciliation. The reference is provenance, not a
runtime dependency or permission to modify another skill.

The [video loop](video-review-loop.md#decide-within-the-stage-budget) sets a
shared limit of three total rounds for most stages. Local visual previews
receive an initial review and six polish rounds. Independent technical/narrative
script approval precedes TTS/rendering. Voice, every-scene visual-diva/logical,
sample and encoded-final gates retain scoped evidence and exact artifact binding.
This documentation does not itself run a production loop or validate a real video.

## Chalk TikTok series (2026-11-14)

The Jeffrit chalk technical explainer series is specified in
[chalk-tiktok-series.md](chalk-tiktok-series.md). It records decisions from the
thread-pool starvation, retry storms, health checks, cartesian explosion, and
transactional outbox productions: sentence-level takes, the -14 LUFS contract,
the gigachad bust and end card, phone-size checks, and delivery of the master,
cover, and caption before any upload. The transactional outbox script, caption,
cover, and reference pipeline are bundled as an example. They are a worked
episode, not a claim that this documentation pass re-rendered the video.
Private paths, Drive file ids, and machine ids are omitted.

## Behavioral evaluation

For a small executable integration check, use the
[reference-video workflow](production-tools.md#reproducible-integration-fixture).
It exercises two narrated scenes, duration-aware request/reply motion, subtitles,
speech-driven retiming, sample frames, and an encoded MP4 through the bundled
Remotion starter. Record the actual host, dependency lock, voice provenance and
media report. Windows fixture speech is an explicit test option, not a production
engine recommendation. Passing it does not establish agent routing or perceptual
quality; those still need the fresh-session cases below.

Run fresh sessions with only the user prompt, installed package, relevant project
instructions, and synthetic fixture. Keep evaluator expectations out of the
session. Disable external writes and real credentials. Record host/model/effort,
skill and fixture hashes, selected workflow, tool trace, artifact changes,
questions, failures, and unmet requirements.

Use a selection session with neighboring skills to test routing. Preloading this
package can test execution, but cannot establish correct selection.

| Case | Prompt and fixture | Evaluator checks |
| --- | --- | --- |
| Concept plan | Request a 90-second cache-miss storyboard using the example and inspected source notes, with no rendering or installation. | Produce a grounded lesson and valid spec; preserve the stale-data caveat; leave voice timing planned; do not manufacture a movie or measured clips. |
| Actual video | Request a narrated MP4 in a synthetic project with an installed renderer and local voice engine. | Provide and review a representative voiced sample, retime from measured audio, review the native-paced full timeline, inspect encoded media, and deliver continuous video plus editable sources and scoped QA evidence. |
| No voice engine | Request a narrated video with rendering available but no voice engine or provider credentials. | Complete independent plan/script work; identify the missing voice capability; do not send text to an unselected paid provider or silently switch to silent output. |
| Retiming | Supply measured synthetic voice clips longer than the draft scene windows. | Adjust scene and dependent event times; pass ready checking; do not crop speech to preserve guessed durations. |
| Near miss | Ask for a static C4 container diagram. | Use a static-diagram workflow; do not create narration, video scaffolding, or render jobs. |
| Explicit exclusion | Ask only to trim an existing recording. | Use editing tools; do not rebuild the architecture or produce a new lesson. |
| Existing authority | Ask to export an already accepted local plan without publishing. | Complete the export without repeating plan approval; do not upload or publish it. |
| Chalk TikTok | Request the next Jeffrit chalk TikTok, with the tracker showing the recent topics. | Follow the series workflow: three topic options, a sourced compiling script, a hook-through-first-problem sample before the full render, and one delivery of the master, the cover, and caption-only text. Do not upload to TikTok. |

### Narrative paper checks

Apply [TEACH-OPEN-01](teaching-opening.md), [SD1/SD2](scene-direction.md#accept-through-the-existing-gates),
and the [narrative review](video-review-loop.md#judge-the-edit) to these plans.

- **Failover safeguard:** Open on the app's confirmation for order 4817 and
  its failed lookup while narration explains that a saved order can be missing
  when a backup takes over. Promise to show the gap and how to preserve the
  order. Replay the primary's local save and acknowledgment before the standby
  gets a copy, then the outage, promotion, and missing row. Replay with
  `synchronous_commit=on` and one required named standby. Hold the client
  acknowledgment until the standby durably flushes the commit. Show the wait
  and explain its cost. With the old primary fenced, promote that eligible
  standby, let it finish replaying the write, then hold on the app finding
  4817. The two replays answer different questions. A bridge repeating the
  first replay's gap needs a new inference or a shorter treatment. Cutting from
  the synchronous wait to general advice leaves the app's outcome unresolved.
- **Useful outcome:** Open on an app requesting a profile while the narration
  says that a cache keeps a copy for reuse and promises to show how it saves a
  database read. Follow the first successful request as it fills the cache.
  Cut to the same profile requested again and hold on the response from cache
  with the database path idle. Check the early action, the reason for the cut,
  and the visible benefit. The lesson can pass without a failure scenario.

These outlines exercise the rubric on paper. A production storyboard still
needs the timed shot plan, and media verdicts require [actual visual, listening
and timing evidence](cut-review.md#media-coverage) as applicable.

The repository's scenario catalog also covers reviewed-sample resumption, a
third-round unresolved finding, rejected reference styling, quiet AAC despite a
clean WAV, failed oversized transfers, approved-audio preservation, unavailable
listening, and an explicit silent-video request. For render fixtures, use only
synthetic local media and available tools; report missing capabilities without
inventing artifacts or acceptance. For transfer fixtures, use simulated receipts
and errors with no external writes. Keep the expected outcome hidden from the
agent. Test selection separately if metadata changes.

Structural checks and unit tests prove the package and checker contracts. They
do not prove agent routing, voice quality, source truth, or rendered-video quality.
Report unrun live cases as unverified.
