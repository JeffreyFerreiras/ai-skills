---
name: system-design-video
description: Storyboard and create a system design explainer, or review a finished export for accuracy, readability and playback defects. Use for shot-by-shot storyboards, animated technical lessons and read-only video QA.
---

# System design video

For review requests, go straight to [export QA](#export-qa). For a new video
or a storyboard request, start below.

## Storyboard first

You are the creator. Make the storyboard and the requested cut yourself
in one turn. Only the final QA review goes to another agent. Work from
the brief, sources, supplied assets and delivery constraints. Leave the
visual style open unless specified.

Before rendering, save an editable storyboard in the episode project.
Reuse an existing board and fill any gaps. Cover the opening through the
last frame, in order. Give each shot a panel and direction.

- Time the shot and sketch the framing, characters or objects and essential
  screen text.
- Show what moves or changes, how the camera follows it and how the shot
  leads into the next one.
- Pair the action with the exact narration or dialogue, speaker and sound
  cues, or mark intended silence.

Trace the action across panels. Keep characters and system state consistent.
Check cause and effect against the source. If a shot only swaps a heading
or pans across a still, show the decision, action or consequence it explains.
Use the supplied recording for timing when available. Otherwise mark times
as estimates and align them to the recording before the final render.

For storyboard-only work, deliver the board and stop. For a full video,
continue directly to the editable cut unless the user requested a pause.
Run one independent review after export unless the user skipped QA. Return
the storyboard, project, export and any findings.

## Export QA

For new native assignments, check the live host catalog (`list_agent_models`
on Codex). Choose the newest compatible model for the role, tools and effort.
Honor user pins and required families. Compare versions numerically within
a family. If a preset or inherited default cannot guarantee that choice,
use a configurable agent with the exact ID, effort and original role limits.
On Codex use `fork_turns: "none"` for overrides. If you cannot verify or
honor the selection, report the limitation and follow the workflow's
fallback rules. Never silently downgrade.

Review the finished export against the user's brief. No storyboard is
required for review. If the export is missing, ask for it or report that
QA is pending. Leave the video and project unchanged.

Use one fresh reviewer. If you made the cut, hand off the export, brief and
sources once. If you are the reviewer, do the checks yourself. If independent
review is unavailable, label any self-check and report the gap.

### Check the file

Use the actual export path. Measure audio only when present. Compare streams,
dimensions, duration, loudness and peaks with the brief. Flag missing narration
or unexpected sound in a silent cut.

```sh
ffprobe -v error -show_streams -show_format -of json master.mp4
ffmpeg -v error -xerror -i master.mp4 -map 0:v:0 -map "0:a?" -f null -
ffmpeg -hide_banner -i master.mp4 -vn -af ebur128=peak=true -f null -
```

### Check the lesson

Watch at phone size and listen at normal speed when sound is expected.
Explain what changed and why from the video alone. Check that explanation
against the source. Look for misleading arrows or state changes, rushed
transitions, obscured text, caption drift, clipping and speech sync problems.
Judge the opening and ending against the brief. Respect the creator's style.

### Report once

Give a short verdict. **Pass** when all applicable checks are complete and
no blocker remains. **Blocked** for a demonstrated defect. **Unverified**
when missing evidence prevents a decision. State what you watched, heard
and measured. Label sampled inspection and any gaps. A probe or stills
alone cannot establish motion or audio sync.

For each blocker give a timestamp or file measurement, the impact and the
smallest correction. Keep taste separate. Stop after reporting. If given
a revised export, check that file and revisit the affected moments.
