# Production tools

Use these helpers for a new Remotion project or repeated production checks. Reuse
an existing project's renderer and commands when available. The Python helpers
need Python 3.10+ and the standard library. They never install packages, choose a
paid provider, publish, or grant review approval.

Commands below run from this skill's directory. `VIDEO_PROJECT` means the user's
chosen project outside the skill. Use the host shell's environment-variable syntax
and quote paths. In CMD, substitute `%VIDEO_PROJECT%` for `$VIDEO_PROJECT`.

## New project and capability check

```bash
python scripts/video_project.py init "$VIDEO_PROJECT"
python scripts/video_project.py preflight "$VIDEO_PROJECT/video-spec.json"
```

Init requires a nonexistent destination. It copies the
[Remotion starter package](../assets/remotion-starter/package.json) and
[v2 fixture plan](../assets/reference-video.json). Adapt the question, sources,
script, style, format and diagram before using it for a real lesson. The fixture
uses 360x640 for cheap testing, not the production default. The starter supports
integer frame rates and a simple vertical layout. Supply node `position` values
in its 1080x1920 SVG coordinates or customize scene code for denser diagrams.
It is a starting composition, not a universal visual design.

In the project, run `npm ci` only within existing installation authority;
the starter includes a lockfile. `npm run studio`, `npm run render`, and
`npm run still -- outputs/frame.png --frame=30` use the pinned renderer.
The first render can require a browser download; prefer an available compatible
browser through Remotion's `--browser-executable` option when appropriate.
Observe the renderer's license for the actual use. The starter uses system Arial
with no bundled fonts or external artwork; pin or bundle authorized fonts when
cross-host pixel identity matters.

Place measured WAVs under `public/audio` and retain that relative path, including
`public/`, in the spec. The starter rejects planned audio at render time. It draws
packets over their duration, applies state labels on completion, and derives all
frames from timeline position. Set `presentation.burn_captions` only when the brief
requires burned subtitles. Otherwise scene teaching captions remain visible and
the aligned subtitle track is delivered separately.

Preflight probes Node, FFmpeg, FFprobe and renderer presence. Pass `--ffmpeg` and
`--ffprobe` to use configured executable paths. By default it looks for Remotion
beside the spec. If the Remotion project is in a subdirectory, use
`python scripts/video_project.py preflight "$VIDEO_PROJECT/video-spec.json" --renderer-root opening-renderer`.
The root can also be absolute. This option changes only the Remotion package lookup.
The spec's directory still anchors narration paths and the storage check. Other
renderers use executable discovery. Package presence establishes inventory only.
Supply `--capabilities capabilities.json` for host-dependent evidence:

```json
{
  "independent_review": {"status": "unknown", "evidence": ""},
  "playback": {"status": "unknown", "evidence": ""},
  "hardware": {"status": "unknown", "evidence": ""},
  "voice": {"status": "unknown", "evidence": ""},
  "alignment": {"status": "unknown", "evidence": ""},
  "listening": {"status": "unknown", "evidence": ""}
}
```

Replace a status with `available` only with concrete evidence. Record measured
GPU/RAM headroom and disk needs, a working selected voice, and the chosen
alignment precision. Use `evidence` to cite the episode record.
Silent work omits voice and alignment. Check the delivered streams during
media review. A silent brief with an audio track still needs a full-span
sound-enabled listen for that track. The helper reports
supplied evidence and disk space, and returns exit 1 for unresolved items. It
does not verify the declared observations, clear a production gate, or prevent
independent plan work.

### Reviewer dispatch and media coverage

Use the [cut contract](cut-review.md) and `video_project.py cut-check` to bind
the lesson opening, scene actions and applicable laptop opening to the exact
playable candidate. Verify its independent cut verdicts before advancement.
Use `--sample-bundle` for named sample excerpts, `--editor-manifest` for
an ordinary rough timeline, and `--native-editor-receipt` for a verified
project-native revision. Rendered finals use the exact delivery file.

Apply these fields during [focused preflight](production-preflight.md). Record
each status for the capability actually observed on the current host and surface.

- For `independent_review`, record the crew duty, concrete worker identity,
  exact native agent type attempted if known and whether it was verified,
  selected model and reasoning effort, dispatch handle or receipt, and observed
  outcome. Use trusted host metadata for actual runtime values. An authorized
  read-only fixture can confirm exact named dispatch for that host and fixture.
  Record a current unknown-type response as reported by the host. A historical
  success cannot clear it. Record evidence that the selected worker is eligible
  for the duty and its verdict contract, and record any verified independent
  fallback's dispatch and scoped duty coverage separately from the native type's
  status. A verified fallback can establish `independent_review` within its
  scope while the native type remains unresolved. A dispatch receipt alone cannot
  establish eligibility or coverage.
- For `playback` and applicable `listening`, record the reviewer, media identity
  and hash, playback surface and speed, actual played and heard intervals, and
  any gaps. Record timestamped picture and applicable sound observations for
  the current revision and required intervals. List a probe, decode, sampled
  frames and ASR as their own diagnostics. Final approval requires a separate
  independent reviewer to watch the exact export continuously at 1× with its
  delivered sound, cite timecoded observations and record the export SHA-256.
  If the runtime cannot present full audiovisual playback, keep that verdict
  pending.

For video with audio, test the review path before episode TTS or rendering.
Have a non-author reviewer play a four-second, non-private MP4 from start to
finish at 1× with sound enabled in the intended session and player. Use one
uncaptioned spoken cue ("Ready" at 00:01) and one visual change (a blue circle
turns green at 00:02). Withhold the expected events and ask what they saw and
heard, and when. Record the fixture SHA-256 and the playback evidence above.
Both observations are required to mark the path available. If the session
omits audio or picture, log the missing interval and have an authorized local
independent playback worker repeat the test in a supported local player, if available.
In closed production, record a capability block when no worker qualifies.
Never request the user's audition as a fallback. Keep
playback pending until a path passes. The fixture establishes capability only
and uses no episode review round.

Use the evidence in the existing stage reservation. Missing required coverage
leaves the applicable verdict pending.

## Previews and encoded checks

```bash
python scripts/video_project.py previews "$VIDEO_PROJECT/video-spec.json"
python scripts/video_project.py media-probe "$VIDEO_PROJECT/video-spec.json" "$VIDEO_PROJECT/outputs/explainer.mp4"
python scripts/video_project.py media-check "$VIDEO_PROJECT/video-spec.json" "$VIDEO_PROJECT/outputs/explainer.mp4" --bridge-record "$VIDEO_PROJECT/scene-bridge-encoded.json"
```

Run `media-probe` first for technical-only diagnostics before independent
reviews. It needs no bridge record. When a bridge is selected, run the combined
`media-check` last, after the current bridge record, reviews, and blind reading are
bound, per the [story bridge contract](story-bridge-contract.md). It requires actual
implementation, encoded samples and distinct independent story verdicts, including
blind interpretation before intent. The media-check CLI rejects a missing record or
mismatched story/timeline/video evidence. With or without a selected bridge,
verify `cut-check --reviews` alongside normal independent encoded final review.
Retain its `reviews_sha256` with the submitted verdicts for that exact candidate.
A probe pass leaves visual quality, perceptual listening, and cue/content
alignment pending. It never approves production. Direct
`check_media` calls used by technical fixtures remain technical checks only.

`previews` returns deduplicated frame indexes around starts, midpoints, completions,
and scene boundaries. Render the relevant indexes with the project's still command;
inspect moving intervals separately. `media-check` probes dimensions, frame rate,
required audio, stream start/end within 0.1 seconds, full decode, and each encoded
audio track's integrated loudness and true peak. It defaults to the documented
-2 dBTP ceiling, reports measurements and commands, and leaves visual quality,
listening and cue/content alignment pending. Destination-specific targets and
declared end holds need the project's own checks. It does not normalize audio or
claim that a matching duration proves synchronization.

For an explicitly silent, non-narrated brief, `media-probe` and `media-check`
accept `--silent-brief` to allow digital silence when both integrated loudness
and true peak read `-inf`. The flag leaves the independent listening verdict
pending. Use the [cut review contract](cut-review.md#verify-the-independent-verdicts)
for per-stream listening receipts and timestamped sound observations.

## Artifact manifests and durable receipts

```bash
python scripts/video_project.py snapshot "$VIDEO_PROJECT" --path src --path video-spec.json --path public --path package-lock.json --plan "$VIDEO_PROJECT/frozen-plan.json"
python scripts/video_project.py record --state "$VIDEO_PROJECT/review-state.json" --manifest "$VIDEO_PROJECT/candidate.json" --entry "$VIDEO_PROJECT/review-entry.json"
```

Save snapshot JSON as `candidate.json` outside the selected paths. Enumerate every
input and output required for the gate, including source, audio/cues, assets,
dependency locks and the exact rendered candidate. The frozen plan records stage,
criteria, workspace/base revision, exclusions, assignments and checks. The helper
hashes actual file bytes and a canonical JSON manifest, includes file modes and
empty directories, and rejects linked paths and embedded Git metadata before
descending into each directory. Windows reparse-point detection uses
filesystem attributes available on Python 3.10+, including directory junctions.
It does not infer scope, follow symlinks, or implement submodule snapshots. For a later
candidate, `--baseline candidate.json` represents removed files with their prior
identity. Treat renames as explicit old-path deletion plus new-path addition and
record the relationship in the plan.

`record` requires an entry `kind` (`dispatch`, `validation`, `review`, `checkpoint`),
`stage`, and `identity`. Use dispatch entries for the loop's attempt/round,
verified native type when available, selected model/effort and dispatch outcome.
Use review entries for findings, decisions and actual inspection coverage on
the exact media. Include command and exit status for validation entries.
It checks the manifest against live artifacts, binds the entry to that digest,
then writes an integrity-checked sequence through atomic file replacement while
retaining `.previous`. A `.lock` rejects concurrent writers. After interruption,
reconcile the writer before removing a stale lock or `.tmp` file. State, backup,
lock and temporary destinations are all checked against candidate scope before
any write; a collision or stale temporary file leaves existing files unchanged.
Keep all state and entry files outside candidate scope. The previous checkpoint
is recovery data, not permission
to rerun an uncertain worker.

These helpers automate artifact identity and receipt persistence. The Supervisor
still reserves rounds from the shared stage budget, validates reviewer identities,
reconciles dispatch, checks criteria and authorizes transitions under the
[review loop](video-review-loop.md). An arbitrary recorded `APPROVE` is not a gate
pass. Do not claim full orchestration or host isolation from these local helpers.

## Reproducible integration fixture

Use [reference_video.py](../scripts/reference_video.py) in a new scratch project.
On Windows, the explicit `--synthesize-windows` option uses local System.Speech
for synthetic test narration, without changing the production voice preference:

```bash
python scripts/reference_video.py prepare "$VIDEO_PROJECT" --synthesize-windows
```

On another host, use `--voice-dir` pointing to authorized PCM clips `send.wav` and
`receive.wav` containing the two fixture sentences. This default fixture keeps
two scenes for older compatibility. For the three-scene worked example with a
bound bridge plan, use the worked example with bound bridge plan below instead.
Preparation records voice
provenance, measures both clips, reports the deliberately short draft's fit errors,
extends scene windows and dependent events, and emits `subtitles.srt`. Original
speech samples remain unchanged; captions use scene-level clip timing, not word
alignment. After installing the starter dependencies in that project:

```bash
python scripts/reference_video.py render "$VIDEO_PROJECT"
```

Pass configured `--ffmpeg`, `--ffprobe` and optional `--browser` paths. Rendering
requires a fresh `outputs` directory and writes one continuous MP4, representative
stills decoded from that MP4 and `media-report.json`. Use the `inspect` subcommand
with the same media-tool paths to recheck an existing export without rerendering;
sample filenames include the encoded file hash. Retain the project lockfile, commands and reports
as reproducibility evidence. The fixture tests integration and retiming, not
production voice quality, viewer comprehension or independent approval. Use the
real lesson's review gates for those judgments.

## Worked example with bound bridge plan

The worked example prepares three scenes (`intro`, `shop-sign`, `retry`) from
the [bundled example](../assets/worked-example/) and binds the bridge implementation source. It leaves
the default two-scene fixture unchanged.

```bash
python scripts/reference_video.py prepare "$VIDEO_PROJECT" --worked-example --synthesize-windows
```

On another host, pass `--worked-example --voice-dir "$VOICE_DIR"` with
authorized PCM clips `intro.wav`, `shop-sign.wav`, and `retry.wav` instead of
`--synthesize-windows`. Preparation copies the example spec and artwork,
measures the three clips, retimes scenes, events, captions, and the bridge
plan, then writes `scene-bridge.json` with the implementation source bound to
the actual `src/scene-artwork.jsx` hash. It adds no reviews and no encoded
evidence.

Install the starter dependencies in that project as described above, then render:

```bash
python scripts/reference_video.py render "$VIDEO_PROJECT"
```

Run the technical probe before dispatching encoded reviewers:

```bash
python scripts/video_project.py media-probe "$VIDEO_PROJECT/video-spec.json" "$VIDEO_PROJECT/outputs/reference.mp4"
```

A probe pass never approves a sample or an encode. It only reports technical
diagnostics for the reviewers to use. Record sample and final responses in the
[worked-example review record](../assets/worked-example/review-record.md).

From the episode project, capture bridge evidence from the actual encode:

```bash
python "$VIDEO_SKILL_DIR/scripts/scene_bridge.py" capture scene-bridge.json outputs/reference.mp4 evidence/bridge-current --output scene-bridge-encoded.json --project .
```

Collect sample and final evidence through independent review in the existing
gates. This includes visual and logical review and the other scoped verdicts
the stage table requires. Sample review comes before full production.

After the current bridge verdicts pass, run the final combined gate:

```bash
python scripts/video_project.py media-check "$VIDEO_PROJECT/video-spec.json" "$VIDEO_PROJECT/outputs/reference.mp4" --bridge-record "$VIDEO_PROJECT/scene-bridge-encoded.json"
```

Media-check results never approve a sample or an encode. Sample and final
acceptance still need the independent reviews in
[production review](production-review.md).
