# Opening and full-cut review

Use this contract within the existing script/storyboard, representative sample,
rough timeline and encoded-final stages. Keep the applicable TEACH-OPEN-01,
story, bridge, voice, technical, visual and logical verdicts. A cut receipt is
evidence for those verdicts and uses their existing round budget.

## Freeze the intended cut

For a requested sample or full video, the Producer selects the format, scope
and audio mode from the brief. For script/storyboard-only work, keep the
independent script and storyboard verdicts and end there. The media cut plan
and timing records apply when a playable deliverable is in scope. The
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

Choose compositions for the lesson's needs. A stable layout can carry several
beats when viewers can follow the subject and see what changes. Treat adjacent
beats on the same set and framing as one scene. A diagram may recur in a
materially reframed shot that changes the focus or what the viewer can see.
The Jeffrit chalk series keeps its six-composition minimum for full cuts.
Count material changes to the set, framing or focal subject for that minimum.
Record what a hold longer than about 20 seconds accomplishes. Give viewers time
to read the result and use motion to show cause and effect.

For a lesson, identify the core mechanism in the brief, including any term
needed to understand the outcome. Explain what it is or does and what outcome
it controls in ordinary language before the walkthrough. Cite the actual
narration or, for a silent lesson, the actual on-screen wording. For example,
when the promise is to explain why work stops after a deadline, explain that a
cancellation token is a signal the running work can check to decide whether
to stop. Explaining the shared time budget alone leaves that mechanism open.
Plan the visible opening action that serves this brief. The independent
beginner reviewer checks the wording against the brief at script review. Give
a fresh media reviewer only the rendered opening and neutral questions for
the first pass. Play through the first teaching handoff, usually the first
10–15 seconds. Ask what changed on screen, what the idea means in their own
words, and what they expect to learn next. Save their answers and timecodes
before sharing the brief, storyboard, transcript, citations or expected answers.
Then compare that first reading with the teaching objective.

For Jeffrit chalk, plan the physical laptop's closed state, visible lid
movement, open state and handoff to the first teaching picture. The Writer
implements the hands-free action and maps it to frames in every lesson sample
and full cut. The Visual QC reviewer checks the moving lid, the absence of
hands and arms, and the handoff in the current cut. A talking hook or a diagram
showing stakes can precede the laptop. Inspect the closing action under the
existing series ending rules.

## Record and validate

Save `cut-plan.json` in the snapshot scope with its hashed production document.
Keep that document at one regular project-local path with no linked components.
The plan, sample, rough and encoded checks all read the same frozen copy.
Use `schema_version: 1`, `format` (`lesson`, `jeffrit-chalk`, or `visual-study`),
`scope` (`full`, or `sample` for a standalone sample), `audio` (`narrated`,
`sound`, or `silent`), `writer_id`, `director_id`, and `production_document`
with a project-relative `path` and lowercase `sha256`. Include the following.

A silent brief can deliver a trackless picture or an audio stream containing
silence. Probe the actual export and check the rough editor's active audio
routing. Any delivered stream requires sound-enabled playback. For a full lesson with audio, set
`sound_effects_required: true` when the brief calls for effects. Full Jeffrit
chalk cuts with sound always require the effects pass. A narration-only lesson
still requires listening to the full assembly and answering the frozen questions.

- `scenes` is an ordered list with `id`, `composition`, `purpose` and `action` on
  every row. Describe the shot and its meaningful action in the action or
  purpose text. Keep the plan and rendered scene ledger mapped to each other.
- `targeted_checks` maps each planned check ID to its `kind` (`geometry` or
  `transition`) and `expected` result. In a full plan, set `include_in_sample`
  to `true` for checks that apply to the representative excerpt and `false`
  for the rest. Every planned check applies to both full-cut stages. A
  standalone sample includes every check it plans. Omit this map only when
  there are no planned targeted checks.
- When a lesson or visual study needs two sample excerpts, freeze their project-relative
  filenames in `sample_excerpts`, keyed by `opening` and `secondary`. Mark
  each check that belongs to the second file with `sample_excerpt: secondary`.
  A second excerpt may test pacing or readability alone. Assign bounded
  geometry and transition checks only where the brief requires them.
  Other sample checks default to the opening. Both clips share the stage budget.
- List external captions or phone overlays actually used at review under
  `phone_review_files`, keyed by `sample` (first excerpt), `secondary`,
  `rough` or `encoded`. Each value lists its project-relative file paths.
  The plan check validates logical path names. Each media check resolves and
  hashes the files assigned to its stage or sample excerpt. Use regular local
  files for overlays on rendered candidates. A native rough receipt can bind a
  linked rough-only overlay.
  Baked captions and platform overlays shown directly on a device need no
  separate file. For those, record the inspected treatment, device or viewport
  and timecodes in the phone review.
- A lesson's `opening` has `mechanism`, the planned visible `action`, and three citations named `definition`,
  `objective` and `walkthrough`. Each has a one-based `line` and an exact `quote`
  from that line in the production document. Use the first walkthrough sentence
  or title the viewer actually hears or reads.
- A full narrated lesson freezes `comprehension_questions` with `actor`,
  `choice` and `consequence`. Write each question from the brief, asking who
  does something specific, why a particular design decision was made, and what
  follows. Keep expected answers in the production document for the Producer.
  For an outbox lesson, ask who writes the outbox record, why it shares a
  transaction with the order, and what a crash after commit means for delivery.
- A Jeffrit chalk plan has `laptop_intro` with concrete shot descriptions under
  `closed`, `moving`, `open` and `teaching_handoff`.

For media review, freeze `cut-timing.json` with the candidate. Use zero-based
frame indexes in the exact playable file or, at rough review, the frozen editor timeline.

- `opening.definition` and `opening.objective` are inclusive two-frame ranges
  of the actual explanation and objective. `opening.walkthrough` is the first
  frame of the walkthrough. `opening.first_action` cites a before/after pair
  ending by that handoff frame. A visual study skips these opening fields.
- `laptop_intro` is the four ordered frames of the Jeffrit intro plan. Cite the
  actual moving lid between the closed and open states, then the teaching
  handoff by the walkthrough onset.
- For a rough or encoded full cut, `scenes` lists each `id`, inclusive `start`,
  exclusive `end`, and an inclusive two-frame `action` pair within that scene.
  If the cut establishes a result that holds still, cite exactly
  `[start - 1, start]` across the join into that scene. Explain what changed
  on arrival and why viewers need the hold. For a deliberately still leading
  shot, cite the outgoing join `[end - 1, end]` and explain what it establishes.
  A lesson still needs the observed opening action by the teaching handoff.
  Adjacent windows cover the cut from frame zero to its end, including the
  ending. A representative sample checks the opening and handoff in the excerpt
  that contains them. Retain normal review of the sample's other required shots
  and any second excerpt.
- `targeted_checks` maps every applicable planned ID to its playable `frames`.
  Supply the indexes as an array per ID, such as `[930]` for geometry or
  `[1158, 1163]` for the inclusive endpoints of a transition. Cover the entire
  interval of possible overlap. For a rendered file the checker decodes all
  frames between the endpoints. For editor review, step through those frames
  on the frozen sequence.
- Use `geometry_frames` and `transition_windows` for additional checks found
  during production. The checker also binds consecutive frames on either side
  of scene joins and lesson handoffs that have no covering transition window.

Run the existing spec and technical media checks as applicable. Run `cut-check`
at plan freeze, then on each exact playable candidate before independent review.
Use `sample`, `rough` or `encoded` as the media stage. Save the JSON output
outside the frozen candidate. Give technical reviewers its digest, frame
indexes, decoded timestamps or editor locators, and the playable candidate.
Give fresh viewers and listeners the blind first pass described above.

For two frozen sample files, pass the opening as `--video` with its own
`--timing`. Supply `--secondary-timing` for the second file. The checker reads
the filenames from the plan and binds the file hash, timebase and assigned
checks for each. Apply any lesson opening, laptop and beginner checks to the first
excerpt. Inspect phone layout, pacing, playback and applicable technical
checks in both. The reviews JSON is keyed by `opening` and `secondary`, each
holding its own roles. Each verdict records the excerpt's `candidate_digest`
and the combined sample's `candidate_digest` in `sample_digest`.

For a playable rough editor timeline, use `--editor-snapshot candidate.json`
in place of `--video`. Use the existing [snapshot command](production-tools.md#artifact-manifests-and-durable-receipts).
In the snapshot's frozen plan, set `rough_editor.timeline` to the project-relative
editor entry file and `sequence` to the active composition or sequence ID,
with the actual `fps` and `frame_count`. List all active
project-relative `source_files`, `audio_files` and `other_inputs` (assets,
cue sheets, settings and dependency locks). In `audio_files` include all
inputs routed to the played output, including any silent delivered track.
Use an empty list for playback with no audio output. For embedded inputs list their
containing file. Include all of them, the cut plan, timing and cited production
document and applicable phone review files in snapshot scope. The verifier checks the live editor's composition,
timebase, active files and sound routing against that declaration. Reopen the
frozen revision for review. The checker verifies snapshot identity and supplies
frame-to-seconds locators. Editor timing uses the declared FPS. Only a rendered
file supplies decoded frame hashes. Final review always takes the exact export.

### Native editor receipts for linked rough inputs

When a rough sequence uses project-relative links or Windows junctions, use
`--native-editor-receipt native.json`. Put the same `rough_editor` declaration
described above in the timing JSON. Check its timeline, active sequence, FPS,
frame count and input lists against the editor before freezing the receipt.

Set `project` to the resolved absolute project root. In `files`, include
exactly the cut plan, timing, cited production document, timeline, active
source/audio/other inputs, and rough-stage phone review files. Key each entry
by its project-relative path using forward slashes, including the link name
the editor uses. Resolve that logical path on the review host, store its
absolute target in `resolved`, and compute `sha256` from the live file bytes.
For example, one inventory entry on Windows looks like this (substitute the
actual SHA-256 and include every required file).

```json
{
  "project": "C:\\video\\lesson",
  "files": {
    "active/mix.wav": {
      "resolved": "D:\\editor-assets\\mix.wav",
      "sha256": "<64 lowercase hexadecimal characters>"
    }
  }
}
```

Pass the receipt for both capture and verdict validation. The checker follows
each logical path and compares its target and bytes with the receipt. A
changed file, a retargeted link (even with identical bytes), or an incomplete
inventory blocks review. A revision needs a fresh receipt and review of the
affected evidence.

Both editor routes retain the evidence key `editor_snapshot_digest`. It holds
the ordinary snapshot's digest or the canonical JSON digest of the native
receipt, depending on the input used. The candidate digest includes that value.

```bash
python scripts/video_project.py cut-check "$PROJECT/cut-plan.json" --stage rough \
  --native-editor-receipt native.json --timing "$PROJECT/cut-timing.json"
```

### Plan and rendered cut commands

```bash
python scripts/video_project.py cut-check "$PROJECT/cut-plan.json" --stage plan
python scripts/video_project.py cut-check "$PROJECT/cut-plan.json" --stage rough \
  --video "$PROJECT/rough.mp4" --timing "$PROJECT/cut-timing.json"
python scripts/video_project.py cut-check "$PROJECT/cut-plan.json" --stage rough \
  --video "$PROJECT/rough.mp4" --timing "$PROJECT/cut-timing.json" \
  --reviews "$PROJECT/cut-reviews.json"
```

The structural pass verifies plan citations, ordering, timeline coverage and,
for rendered files, decoded frame provenance. Identical frames cannot support a claimed change.
Different frame hashes can result from captions, noise or a decorative change,
so visual reviewers must judge the actual composition and action. Frame and
audio-stream checks do not establish speech, audible effects or playback.

## Verify the independent verdicts

Use the existing stage assignments. Every entry in `cut-reviews.json` has
`reviewer_id`, `candidate_digest` from the cut-check output, and `decision`.
Reviewers give concrete observations or report a finding or coverage gap. For a
cut defect, add a `findings` entry with `criterion`, `observation` and `frames`
on that exact digest, then return `REVISE` or `BLOCK`. Cite one frame or both
endpoints of an inclusive range. Keep the finding ID and disposition in the stage
ledger. A capability gap can be recorded without claiming to have observed a
defect. Structural checks and scoped claim checks stay in their own evidence.

- `visual` compares the actual compositions before and after every cut, tracks
  meaningful action through every full-cut scene, and considers the duration of
  contiguous sets. For a full cut, record `scenes` keyed by scene ID, each with
  `observed_composition_id`, `observed_composition`, `observed_action`,
  `teaching_contribution` and `action_frames` matching its before/after pair.
  Describe the change and the consequence a viewer can infer. Reuse a
  composition ID whenever that composition returns. For full Jeffrit chalk
  cuts, record `distinct_compositions_accepted` and count the IDs toward the
  series' minimum. `long_hold_rationale` is required for a flagged hold. A state
  label or highlight can reinforce an action. Verify the action itself. For
  Jeffrit chalk, record `hands_free_physical_laptop` and
  `laptop_intro` observations keyed by the four planned phase names. Each has
  `frames` containing its exact phase frame and an `observation` describing
  the picture the reviewer saw at that frame.
- Play the animated sequence at phone size, including its busiest moment. Set
  `visual.phone_size_inspected` after that viewing, and record the viewport or
  device in the ledger. `visual.layout_checks` records `frames`, a `subject`
  observation about what the eye follows, an `observation` about overall
  balance and readability, and `caption_area` for each inspected layout. Check
  the delivered subtitle treatment or the reserved native subtitle area with
  the planned overlay at target scale. If separate files are used, confirm
  their path-to-SHA-256 map under `visual.phone_review_files`. Record when
  the brief requires neither captions nor a reserved overlay area.
  Cite at least one layout per full-cut scene. Check consequential changes in
  motion at this scale in addition to inspecting the full-size frame.
- `editorial` is a separate verdict from a different reviewer than `visual`.
  Judge the cut in sequence and cite `progression`, `pacing` and
  `ending_or_handoff`, each with an `observation` and `frames`. Describe what
  motivates the cuts, whether the viewer has time to follow the change, and
  how the sample hands off or the full cut resolves its opening. For a visual
  study, judge these against the study's brief. State the actual viewing and
  listening coverage in the stage ledger.
- Keep Visual QC distinct from technical and editorial across the stage.
  Technical and editorial can share a qualified reviewer with separate verdicts.
- `technical` records the bounded checks when the evidence contains geometry
  frames or transition windows. Use the existing verifier or technical or
  logical reviewer assignment. In `targeted_checks`, report `frames` and an
  `observation` for each applicable planned ID. The cited frames must match
  that ID's current playable timing. Judge each observation against the frozen expected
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
  required frames or windows. The checker binds the evidence and verifies
  coverage. The reviewer measures angles and judges the observed continuity.
- `beginner` records `definition`, `objective`, `first_action` and
  `walkthrough_handoff` as objects with `observation` and `frames`. Let the
  reviewer choose their own timecodes for each event before revealing timing
  evidence. Map those citations to frames inside the corresponding observed
  event and to the onset or an immediately adjacent frame for the handoff.
  In `definition`, give the actual wording and add `plain_language` in the
  reviewer's own words. In `objective`, name what the viewer expects to learn.
  In `first_action`, describe the before and after states seen in the cut and
  cite two distinct frames from the action window, one for each state.
  For rendered playback, the validator compares the decoded pictures at
  those exact frames. The reviewer judges whether the change shows the
  brief's intended action.
  Record `answered_before_brief: true` only when the first response was
  captured before disclosing the intended answer. Use `opening_source` of
  `heard_rendered_speech` for spoken openings in a rendered sample, rough cut
  or final file, or `read_rendered_picture` when the teaching text is visible.
  For editor review use `heard_editor_speech`
  or `read_editor_picture`.
- `playback` records `coverage` of `continuous_1x_picture_and_sound`, or
  `continuous_1x_picture` only for trackless playback. If a silent brief has
  audio, monitor the delivered sound throughout at 1x. For a rendered file
  with multiple audio streams, select each stream separately for a full
  sound-enabled playback. Record `silence_checks` keyed by the exact FFprobe
  indexes in `media.audio_streams` (for example, `"1"` and `"3"`). Each
  entry includes `confirmed_silent: true`, the actual listening `observation`
  and `frames` from first to last. A single audio stream or editor output
  can use one `silence_check` with the same fields. Audible content requires revision. Missing
  listening leaves the verdict pending, even with silent loudness readings.
  In `sound` mode, record `audible_content` with the `frames` where the
  reviewer heard the brief's intended sound, an `observation` describing
  what they heard there, and `heard_expected_sound: true`. If the sound is
  missing, report the finding. If listening is unavailable, leave playback pending.
  Record `played_frames` from the
  first through the last frame of the exact candidate, and a
  `playback_observation` with `observation` and `frames` from that continuous
  pass. At final review, play the exact final export with its delivered sound
  at normal speed. The candidate digest includes the file's SHA-256.
  On an editor rough pass, also record `editor_playback` with the actual
  `timeline`, `sequence`, `fps`, `frame_count`, and in-order `observations` with
  `frames` and `observation`, starting at frame zero and ending at the last
  frame. Describe the picture and any sound from that playback.
  For a full narrated lesson, include `narration_continuity` with `observation`
  and `frames` for pace and continuity across joins in the current mix.
  Include `comprehension_answers` keyed by the three frozen question IDs, each
  with the exact `question`, the listener's answer in `observation`, and
  `frames` locating the supporting speech. Give the fresh listener the media
  and neutral frozen questions. Record their answers and
  `answered_before_brief: true` before sharing the brief, storyboard,
  transcript or expected answers. For full cuts requiring effects, include
  `sound_effects_accepted` and `sound_effects` entries with `frames` (inclusive
  pairs) and an `observation`. Listen for relevant effects at action, transitions,
  payoff and ending. Check audibility and appropriate levels under narration.

Before advancing a media stage, run `cut-check` again with `--reviews` and
require `cut_review_records_valid: true` alongside the stage's other
requirements. This field covers receipt structure and binding. The Producer
checks who actually reviewed the artifact and what they could perceive.
If viewing or listening is unavailable, preserve actual partial
coverage and leave the required verdict pending. Samples, ASR and audio
metrics provide separate diagnostic evidence. A material change to the plan,
timing or file requires current evidence and affected verdicts within the
existing stage budget.
