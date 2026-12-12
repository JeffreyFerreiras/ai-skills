# Opening and full-cut review

For script or storyboard work alone, apply the lesson-opening check below to
the cited script lines and finish at the applicable script/storyboard verdicts.
The cut plan, timing and media receipts apply when producing a playable
deliverable. Keep the applicable TEACH-OPEN-01,
story, bridge, voice, technical, visual and logical verdicts. A cut receipt is
evidence for those verdicts and uses their existing round budget.

## Freeze the intended cut

The Producer selects the format, scope and audio mode from the brief. The
Visual Director plans the opening and an ordered map of actual visible
compositions. The Writer integrates it into the script and storyboard before
TTS or rendering. For each scene, record what the audience sees, what changes
from before to after, and what that change teaches or contributes to the story.
Use a stable composition identifier when returning to the same set and view.
For diagrams with recurring artwork or motion, identify bounded checks during
planning. Name art edges that the intended projection keeps parallel, recurring
views where geometry might drift, and transitions that move a single object or
swap mutually exclusive labels. Record the expected result for the verifier.
Give each required occurrence its own check ID, including separate appearances
of reused artwork that each need inspection.

Full Jeffrit chalk cuts need at least six materially distinct compositions.
In other formats a steady layout can show a complete explanation through
consequential changes within the shot. Adjacent chalk beats on the same
unchanged set or framing form one held scene.
A heading, caption, highlight, camera nudge, wipe or renamed scene ID cannot
make it a new scene. A diagram may recur in a materially reframed shot that
changes the focal subject and what the viewer can see or infer. Record the
reason for holds longer than about 20 seconds. Hold a result long enough to
read it and use action to communicate cause and effect across the cut.

For a lesson, identify the core mechanism in the brief, including any term
needed to understand the outcome. Explain what it is or does and what outcome
it controls in ordinary language before the walkthrough. Cite the actual
narration or, for a silent lesson, the actual on-screen wording. For example,
when the promise is to explain why work stops after a deadline, explain that a
cancellation token is a signal the running work can check to decide whether
to stop. Explaining the shared time budget alone leaves that mechanism open.
The independent beginner reviewer checks the wording against the brief at
script review and against the actual audience experience at the media gates.

For Jeffrit chalk, plan the physical laptop's closed state, visible lid
movement, open state and handoff to the first teaching picture. The Writer
implements the hands-free action and maps it to frames in every lesson sample
and full cut. The Visual QC reviewer checks the moving lid, the absence of
hands and arms, and the handoff in the current cut. A talking hook or a diagram
showing stakes can precede the laptop. Inspect the closing action under the
existing series ending rules.

## Record and validate

Save `cut-plan.json` in the snapshot scope with its hashed production document.
Use `schema_version: 1`, `format` (`lesson`, `jeffrit-chalk`, or `visual-study`),
`scope` (`full`, or `sample` for a standalone sample), `audio` (`narrated`,
`sound`, or `silent`), `writer_id`, `director_id`, and `production_document`
with a project-relative `path` and lowercase `sha256`. Include the following.

- `scenes` is an ordered list with `id`, `composition`, `purpose` and `action` on
  every row. Describe the shot and its meaningful action in the action or
  purpose text. Keep the plan and rendered scene ledger mapped to each other.
  For a full cut, set `resolution_scene` to the scene that settles the brief's
  question or visual premise. Credits or a series sign-off can follow it.
- `targeted_checks` maps each planned check ID to its `kind` (`geometry` or
  `transition`), `expected` result, `scene_ids` and positive integer
  `occurrence`. Give one scene ID for a
  check inside a scene or two adjacent IDs in order for a transition across
  their join. Number successive events in the same scene or join in playback
  order. Use the same occurrence number for properties of the same event.
  For example, the outbound pin is occurrence 1 and the return is occurrence 2.
  The return pin and its state label can both be checked at occurrence 2.
  Different events need distinct, ordered windows. Give a
  returning appearance its own scene locator. In a full plan, set `include_in_sample`
  to `true` for checks that apply to the representative excerpt and `false`
  for the rest. Every planned check applies to both full-cut stages. A
  standalone sample includes every check it plans. Omit this map only when
  there are no planned targeted checks.
- A lesson's `opening` has `mechanism`, the episode's intended visible `action`,
  and three citations named `definition`,
  `objective` and `walkthrough`. Each has a one-based `line` and an exact `quote`
  from that line in the production document. Use the first walkthrough sentence
  or title the viewer actually hears or reads. Freeze its planned scene ID in
  `opening.walkthrough_scene`.
- A Jeffrit chalk plan has `laptop_intro` with concrete shot descriptions under
  `closed`, `moving`, `open` and `teaching_handoff`.
- For a full narrated lesson, freeze `comprehension_questions` with `actor`,
  `choice` and `consequence`. Write concrete questions using the brief's
  actual participants, design choice and outcome. Set `sound_effects_required`
  to true when a nonchalk brief calls for an effects pass.
- For separate phone-review captions or overlays, list canonical project-relative
  paths in `phone_review_files` under their applicable stage (`sample`, `rough`
  or `encoded`). In split samples put a `phone_review_files` list inside each
  applicable `sample_excerpts.<id>` assignment. The plan checks the names.
  Each media check reads and hashes only the files used by its stage or excerpt.
  Baked captions and a device's native subtitle area can be reviewed directly.

For media review, freeze `cut-timing.json` with the candidate. Use zero-based
frame indexes in the exact playable file or rough editor timeline.

- `opening.definition` and `opening.objective` each give the first and last
  frame of the actual explanation or objective, both inclusive. Both ranges
  end before `opening.walkthrough`, the first frame of the walkthrough in
  the frozen `opening.walkthrough_scene`.
  `opening.first_action` cites a before/after pair. The later frame may be
  the walkthrough onset and must be no later. A visual study skips these fields.
- `laptop_intro` is the four ordered frames of the Jeffrit intro plan. Cite the
  actual moving lid between the closed and open states, then the teaching
  handoff by the walkthrough onset.
- For a rough or encoded full cut, `scenes` lists each `id`, inclusive `start`,
  exclusive `end`, and an `action` pair giving the before and after frame
  indexes within that scene. These two frames can be separated in time. For
  a held image that changes at the cut, cite the exact adjacent frames on
  arrival, or on departure from the opening scene.
  Adjacent windows cover the cut from frame zero to its end, including the
  ending. A representative sample checks the opening and handoff in the excerpt
  that contains them. Retain normal review of the sample's other required shots
  and any second excerpt. Supply `excerpt_scenes` with `id`, inclusive
  `start` and exclusive `end` for the frozen walkthrough scene, any assigned
  technical checks and any named editorial handoff, on the excerpt's own
  timeline. Where none of these bindings apply, the map may be omitted or
  empty. A populated map may cover only part of the excerpt. List its
  windows in playback order. For each entry after the first, inspect the
  exact join window at its start. If two listed windows are separated,
  also step from the last frame of the earlier window through the first
  frame of the later one. Both observations belong in technical review,
  including for a single-file visual study. A targeted check assigned to
  a two-scene join still requires those scene windows to meet.
- In a full cut, set `resolution_frame` to the frame in `resolution_scene`
  where the audience sees the intended resolution. For a lesson-opening
  sample, the editorial handoff is the actual `opening.walkthrough` frame.
  A visual study defaults to its final frame. When a sample hands off elsewhere,
  freeze `sample_handoff_scene` and supply its `excerpt_scenes` window and
  `resolution_frame`. Beginner review still covers the actual walkthrough onset.
- `targeted_checks` maps every applicable planned ID to its encoded `frames`.
  Supply the indexes as an array per ID, such as `[930]` for geometry or
  `[1158, 1163]` for the inclusive endpoints of a transition. Cover the entire
  interval of possible overlap. All frames between the endpoints are decoded.
- Use `geometry_frames` and `transition_windows` for additional checks found
  during production. The checker also binds consecutive frames on either side
  of scene joins and lesson handoffs. At each join frame `j`, record a separate
  continuity observation for the exact window `[j-1, j+1]`. Keep longer
  transition observations and targeted label or object checks as well.
  Overlapping checks share the decoded frames.

Run the existing spec and technical media checks as applicable. Run `cut-check`
at plan freeze, then on each exact playable candidate before independent review.
For a playable file, use `sample`, `rough` or `encoded` as the media stage.
Save the JSON output outside the frozen candidate and include its digest,
frame indexes, decoded timestamps and playable file in reviewer packets.

```bash
python scripts/video_project.py cut-check "$PROJECT/cut-plan.json" --stage plan
python scripts/video_project.py cut-check "$PROJECT/cut-plan.json" --stage rough \
  --video "$PROJECT/rough.mp4" --timing "$PROJECT/cut-timing.json"
python scripts/video_project.py cut-check "$PROJECT/cut-plan.json" --stage rough \
  --video "$PROJECT/rough.mp4" --timing "$PROJECT/cut-timing.json" \
  --reviews "$PROJECT/cut-reviews.json"
```

The structural pass verifies plan citations, ordering, timeline coverage and
decoded frame provenance. Identical frames cannot support a claimed change.
Different frame hashes can result from captions, noise or a decorative change,
so visual reviewers must judge the actual composition and action. Frame and
audio-stream checks do not establish speech, audible effects or playback.

### Split representative samples

For two or more separate files in one sample round, freeze `sample_excerpts`
in the cut plan before rendering. Each excerpt ID names its expected
project-relative `video` path, an `opening` boolean and its `checks` (the
assigned targeted check IDs). Reserve each excerpt path for a file and each
parent path for a directory. Assign every applicable sample check once.
For a lesson, assign the opening, beginner and applicable laptop evidence
to exactly one excerpt. Visual studies set `opening` to false throughout.
A nonopening excerpt defaults to its last frame for the editorial handoff.
Any excerpt's assignment can specify a `handoff_scene`. For a named handoff, map that
scene in the excerpt's local `excerpt_scenes` and give its `resolution_frame`.

For example, the plan can assign `intro` to `samples/intro.mp4` with
`opening: true` and an empty `checks` list, and `transfer` to
`samples/transfer.mp4` with `opening: false` and `checks: ["pin-arrives"]`.
Save one bundle keyed by those same excerpt IDs. Each entry has `video`
with the frozen `path` and actual file `sha256`, plus a `timing` object
using frame numbers local to that file. Include the opening and laptop timing
in the opening clip, and bind each technical check to its assigned clip.

```bash
python scripts/video_project.py cut-check "$PROJECT/cut-plan.json" --stage sample \
  --sample-bundle "$REVIEW/sample-bundle.json"
python scripts/video_project.py cut-check "$PROJECT/cut-plan.json" --stage sample \
  --sample-bundle "$REVIEW/sample-bundle.json" --reviews "$REVIEW/sample-verdicts.json"
```

Give each reviewer the exact file and its evidence under `evidence.excerpts`.
Key the verdict file by excerpt ID, with each clip's role verdicts citing its
own candidate digest. Keep Visual QC distinct from technical and editorial reviewers
across the sample round. Record the technical, composition, editorial and
independent [media coverage](#media-coverage) verdicts for each file. Listen wherever the brief
requires sound and complete each clip's applicable technical checks.
The opening clip also needs its beginner
and applicable laptop verdict evidence. Advance the existing sample stage
only on the complete verified bundle alongside its other required reviews.
A single-file sample continues to use `--video` and `--timing`.

### Playable editor preview at rough review

In `cut-timing.json`, record `editor_preview` with the selected `composition`,
project-relative `timeline` entry file and the active editor's `fps` and
`frame_count`. List every file driving playback in `active_inputs`, including
the timeline, imported scenes, composition props, assets, audio, project data,
renderer configuration and dependency lock as applicable. Use project-relative
paths with forward slashes. Include those files, the cut plan, timing and
cited production document in the [snapshot](production-tools.md#artifact-manifests-and-durable-receipts).
Use the exact project-relative names in the manifest for the plan and timing.
The ordinary manifest uses regular files and link-free paths. Store the
manifest outside this scope.
Include the rough phone-review files in snapshot scope. For native rough
review, list phone-preview captions and overlays under `phone_review_files.rough`
and include them in the verified receipt inventory, including linked files.
List an overlay in `editor_preview.active_inputs` only when the editor loads
it during playback. Other stages can use the same plan without the rough-only files.
In a silent brief, explicitly
set `editor_preview.has_audio` to reflect the actual playback output and
have Technical confirm that value in `technical.editor_preview`.

```bash
python scripts/video_project.py cut-check "$PROJECT/cut-plan.json" --stage rough \
  --editor-manifest "$REVIEW/editor-manifest.json" --timing "$PROJECT/cut-timing.json"
```

The verifier reloads the frozen composition and provides that playable revision
to reviewers. Every editor preview needs a Technical verdict, including a
single scene without geometry, transition or targeted checks. In
`technical.editor_preview`, the independent technical reviewer
records the live editor's `timeline`, `composition`, `fps` and `frame_count`.
Independently inventory the actual playback inputs, record their paths under
`active_inputs` and describe how the complete set was checked in `inputs_checked`.
The CLI verifies the declared files. The reviewer checks the editor for omitted
inputs and reports an incomplete inventory as a finding.
The command checks snapshot integrity and timing and lists
`inspection_frames` for direct inspection at the editor playhead. Step the
required geometry frames and every consecutive frame in each transition window.
Visual QC steps each `editor_actions` sequence and returns an ordered array
of the same name, with its exact `frames` and an `observation` describing the
visible change. Check each laptop phase, lesson opening, scene, layout and
editorial criterion as for a rough file. Review the entire composition using
either [media coverage](#media-coverage) method. If the editor cannot
provide the required inspection, leave the gate pending or review a playable
rough export. Rerun the same command with `--reviews`, then record the receipt
against the current snapshot. Encoded-final verification uses `--video` on
the exact delivery file.

For a project-native snapshot with linked inputs or an embedded repository,
use `--native-editor-receipt` in place of `--editor-manifest` at rough review.
At plan freeze, the same option verifies a receipt containing only the cut
plan, its production document and the revision file. Pass `--project` when
the plan is below the project root. Give the CLI the plan and timing paths
through their logical locations in the project, including any junctions.
In a native split-sample plan, reserve canonical project-relative paths for
future excerpt files. The staged sample bundle verifies each actual file
and its hash after export.
Use the project's native tooling to identify the currently playing revision
and resolve its actual inputs, including active files inside embedded repositories.
Refresh a UTF-8 file containing that native revision ID at evidence capture
and again from the live project at verdict verification. Store the receipt
outside the candidate. It has the following fields.

- `project` is the absolute project root. `revision` is the native revision ID
  and `revision_file` is the project-relative path to the refreshed ID file.
- At rough review, `files` maps each declared active editor input, rough phone
  file, cut plan, timing file, production document and revision file to its
  absolute `resolved` file path and byte
  `sha256`. Record individual files under their logical project-relative paths.
  The CLI checks each target and its byte hash twice, including the active
  playback files, then checks that file identities and modification metadata
  stayed stable. Keep the editor on one native revision during the check.
  Leave the gate pending and capture fresh evidence if an input changes.

The technical reviewer confirms the live `native_revision` in
`technical.editor_preview`. Apply the same frame stepping, timing, listening
and independent verdict checks. Save the verified cut receipt against the
native snapshot using the project's existing recording procedure.

### Take a linked native plan into playable-file review

When a production document lives behind a link, stage the playable-file
review in a new, link-free directory outside the native project and its linked
targets. Keep the same frozen plan for sample and encoded review.

1. Rerun the current native plan or rough command. Compare the plan's
   `native_receipt_digest` or the rough cut's `evidence.editor_manifest_digest`
   with the frozen receipt digest. The rough cut's `evidence.candidate_digest`
   identifies the evidence sent to reviewers. Verify current resolved targets
   and hashes before copying. Use the rough receipt for editor timing. Keep
   the revision stable through transfer.
2. For files carried from native review, copy from the verified absolute
   targets into new regular files at the original project-relative paths.
   Compare each copy's SHA-256 with its frozen entry, including the plan
   and cited production document. Freeze export-specific timing and any
   sample or final phone overlays with the exact render package. Stage
   those files at their declared paths and verify their bytes against that
   package. An export-only overlay first enters evidence at its media stage.
   Rerun the native check after copying to detect source changes during transfer.
3. Run ordinary sample or encoded `cut-check` on the copied plan with
   `--project` set to the new root. Pass the exact playable file to `--video`
   and its timing to `--timing`. For a split sample, stage each excerpt at its
   frozen relative path, check its hash against the sample bundle and use
   `--sample-bundle`. Collect fresh evidence and verdicts for each media stage.

## Verify the independent verdicts

Use the existing stage assignments. Every entry in `cut-reviews.json` has
`reviewer_id`, `candidate_digest` from the cut-check output, and `decision`.
Use the exact dispatch identity for each writer, director and reviewer.
Reviewers give concrete observations or report a finding or coverage gap. For a
cut defect, add a `findings` entry with `criterion`, `observation` and `frames`
on that exact digest, then return `REVISE` or `BLOCK`. Cite one frame or both
endpoints of an inclusive range. Keep the finding ID and disposition in the stage
ledger. A capability gap can be recorded without claiming to have observed a
defect. Structural checks and scoped claim checks stay in their own evidence.

- `visual` compares the actual compositions before and after every cut, tracks
  meaningful action through every full-cut scene, and considers the duration of
  contiguous sets. For a full cut, record `scenes` keyed by scene ID,
  each with the timed before/after `action_frames`, `observed_composition_id`,
  `observed_composition`, `observed_action` and `contribution_to_brief`. State
  what the action contributes to the lesson, story or visual study. Assign
  composition IDs from the rendered picture and reuse the same ID whenever a
  composition returns. For a full chalk cut, confirm `distinct_compositions_accepted`
  and assess the six-composition minimum. Identical normalized descriptions
  must use the same composition ID.
  Adjacent windows with one observed composition form a single hold. When
  it exceeds about 20 seconds, give its `long_hold_rationale` on the first
  scene in that span. A later return after a different composition starts a new hold.
  Reject artificial segments or actions that only change a heading, caption or
  highlight. For Jeffrit chalk, record `hands_free_physical_laptop` and
  `laptop_intro` observations keyed by the four planned phase names. Each
  contains an `observation` and `frames` with its actual single phase frame.
- Set `visual.phone_size_inspected` after inspecting the sequence at phone size.
  In `visual.phone_review_files`, reproduce the inspected path-to-SHA-256 map
  from the stage or excerpt evidence when separate files were used.
  `visual.layout_checks` records `frames`, `observation`, `subject`, `motion`,
  `balance` and `caption_area`. Describe what moves, what changes as a result,
  how the viewer follows it, and whether the intended captions fit. For a
  captionless brief, state the treatment actually seen. Cite a layout for
  each full-cut scene and each mapped sample scene. Check the whole
  frame at delivery size and phone size, including focal hierarchy, visual
  weight, spacing, alignment, scale and caption collisions. When a clock
  panel, service boards and notebook share the image, judge how they balance
  together. Finding each object inside the safe area does not settle the layout.
- `editorial` is a separate verdict from a different reviewer than `visual`.
  Judge the cut in sequence and cite `progression`, `pacing` and
  `ending_or_handoff`, each with an `observation` and `frames`. Describe what
  motivates the cuts, whether the viewer has time to follow the change, and
  how the sample hands off or the full cut resolves its opening. Cite the
  bound `editorial_frame` explicitly in `ending_or_handoff.frames`, by itself
  or as an endpoint of the observed range. For a visual
  study, judge these against the study's brief. State the actual viewing and
  listening coverage in the stage ledger.
- `technical` verifies every editor preview and named sample excerpt.
  It also records any targeted, geometry or transition checks on rendered
  files. Use the existing verifier or technical or
  logical reviewer assignment. In `targeted_checks`, report `frames` and an
  `observation` for each applicable planned ID. The cited frames must match
  that ID's encoded timing. Judge each observation against the frozen expected
  result. For additional frames and joins, use `geometry_checks` and
  `transition_checks`. In `geometry_checks`, cite one `frames` entry
  per required frame and record the measured angles, clearances or other
  observations against the intended projection. Distinguish deliberate
  perspective from edges meant to stay parallel. In `transition_checks`, cite
  each required window by its two endpoints. Step every consecutive frame
  and check object counts, identity continuity, and mutually exclusive labels.
  Whole-scene snapshots cannot establish this coverage. Cite defect frames
  in `findings`, even when the defect lasts for a single frame. Both arrays
  carry an `observation` for each entry. Use an empty array for a check with no
  required frames or windows. When a required Technical verdict has no
  targeted, geometry or transition checks, record `technical.frame_observation`
  with `frames` containing one inspected frame index and an `observation`
  describing the condition seen there on the current timeline or excerpt.
  The checker binds the evidence and verifies
  coverage. The reviewer measures angles and judges the observed continuity.
- `beginner` inspects the rendered opening before full production, typically
  the first 10–15 seconds through its teaching handoff. Capture the unaided
  response before revealing the brief and record `answered_before_brief: true`.
  In `definition`, `objective`, `first_action` and `walkthrough_handoff`, give
  `frames` and an `observation` from the corresponding opening interval.
  Include the reviewer's own explanation in `definition.plain_language` and
  their learning expectation in `objective.observation`. For `first_action`,
  describe the before and after states and choose two distinct frames inside
  the action window. The checker compares the decoded pictures at those exact
  frames in the reviewed file. The reviewer judges what the change teaches.
  Use `opening_source`
  of `heard_encoded_speech` for narrated files or `read_encoded_picture` for
  visible teaching text in a sound-only or silent cut. For the editor route,
  use `heard_editor_speech` or `read_editor_picture` respectively.
  The beginner may hear the actual speech separately before answering.
  Subtitles and ASR alone cannot establish listening.

### Media coverage

For each sample excerpt, rough timeline and final export, use either route
on one exact candidate digest. Keep the independent `playback` verdict in
both routes. On the final include the file SHA-256 in `playback.export_sha256`.
Record reviewers, methods, timecodes, inspected frames or ranges, heard
intervals, channel coverage and gaps in the stage ledger. Never describe
frame inspection or separate listening as simultaneous playback.

**Separate passes** use `playback.coverage: separate_review`.

- Visual QC records `visual.inspection_method` and the visual evidence above.
  Follow the full sequence using timed frames, motion excerpts or video alone.
  Inspect before, during and after actions, cuts, holds, captions and the
  ending or handoff. Step consecutive frames where needed to judge motion.
  Record only inspected intervals. A few isolated stills cannot show pacing.
- With audio, the independent listener supplies the `playback` verdict.
  Hear the actual mix at intended pace, directly or decoded from this
  candidate. Overlapping excerpts may cover the whole track. Record
  `playback.listening_check` with full-span `frames` (zero through the last
  picture index) and an `observation` about what was heard. Check stereo
  balance on the delivered channels. A mono extraction cannot establish it.
- With audio, also include the independent `technical` verdict even on a
  single shot. In `technical.sync_check` supply `frames`, an `observation`
  comparing measured cues to visible events and `aligned: true` only on
  success. Check stream offsets and drift, speech, effects and captions as
  applicable at the start, across edits and near the end. Cite a specific
  comparison and retain the distributed checks in the ledger. Equal durations
  alone cannot prove sync.
- For trackless video, the Playback Reviewer supplies a timed motion
  observation in `playback.visual_check` with `frames` and `observation`.
  Omit listening and audio sync checks.

**Continuous playback** is optional. Only when the reviewer actually played
the full candidate at 1×, use `playback.coverage: continuous_1x_picture_and_sound`
with delivered sound enabled or `continuous_1x_picture` for trackless video.
Include full-span `played_frames` and a timecoded `playback_observation`
with `frames` and `observation`. Omit these fields for separate passes.

Both routes retain the same stage, technical timing and quality checks.

- Rendered evidence records `media.picture_span_seconds` and per-stream
  `media.audio_span_seconds` as exact start and exclusive end times in
  rational seconds. Audio must fit within the picture playback interval.
  A leading audio segment or a tail beyond the last displayed frame requires
  an aligned export and a fresh review. The checker uses per-stream timestamp
  ticks and durations, falling back to decoded frame times and lengths if
  the container omits a stream duration. Unresolved timing leaves review pending.
- For a silent brief with a delivered track, listen with sound enabled. Include
  `silence_check` with `confirmed_silent: true`, full-span `frames` and an
  actual listening `observation`. With multiple streams, play each separately
  and supply one such entry per stream under `silence_checks`, keyed by the
  exact FFprobe indexes in `media.audio_streams` as strings. Audible content
  requires revision. For `audio: sound`, record the heard `audible_content`
  with `heard_expected_sound: true`, `frames` and `observation`.
- On rough and final full narrated lessons, a fresh listener hears the
  assembled mix at its intended pace. Record `answered_before_brief: true`
  after capturing the first answers, and cite a `narration_continuity`
  observation across an edit. Give `frames` and `observation` for continuity
  and for each `comprehension_answers` entry. Key answers by `actor`, `choice`
  and `consequence`, repeat each frozen `question`, and record what the
  listener could explain. Full chalk cuts with sound and other briefs that
  require effects also supply `sound_effects_accepted: true` and
  `sound_effects` with inclusive frame pairs and listening observations.

Before advancing a media stage, run `cut-check` again with `--reviews` and
retain the verified verdict file and its exact `reviews_sha256` from the
receipt. `cut_review_records_valid` and the existing
`independent_cut_verdicts_verified` report structural validation and candidate
binding for the submitted verdicts. Require independent perception alongside the stage's other
requirements. If viewing or listening is unavailable, preserve actual partial
coverage and leave the required verdict pending. A material change to the plan,
timing or file requires current evidence and affected verdicts within the
existing stage budget.
