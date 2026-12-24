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
visual style open unless specified. Default to animation throughout the
lesson. Honor an explicit request for slides or another format.

Before rendering, save an editable storyboard in the episode project.
Reuse an existing board and fill any gaps. Cover the opening through the
last frame, in order. Give each shot a panel and direction.

- Time the shot and sketch the framing, characters or objects and essential
  screen text.
- For each teaching beat, sketch the starting state, the action and its
  visible consequence. Show how the camera follows the action and how
  the shot leads into the next one.
- Pair the action with the exact narration or dialogue, speaker and sound
  cues, or mark intended silence.

Trace the action across panels. Keep characters and system state consistent.
Check cause and effect against the source.
Mark intentional holds so viewers have time to read or take in a result.
Use the supplied recording for timing when available. Otherwise mark times
as estimates and align them to the recording before the final render.

For storyboard-only work, deliver the board and stop.

## Animate the lesson

Continue directly to the editable cut unless the user requested a pause.
Use the storyboard to stage the action. In an animated cut, show the
change unfolding within scenes instead of sequencing still panels.
For a human story, animate actions and reactions. A shopper taps Retry,
then looks back and forth between two receipts. For a system, animate
the mechanism. Jobs arrive faster than the worker can finish them, so
the queue grows on screen. Carry the resulting state into the next shot.

Run one independent review after export unless the user skipped QA. Return
the storyboard, project, export and any findings.

## Export QA

Give each new native agent the newest model that supports its role, tools and
effort. Honor any model, effort or family the user named. Choose from what this
host lists: a catalog tool such as Codex's `list_agent_models`, or the model
options on the agent tool, as in Claude Code. A listed family alias such as
`opus` is a valid choice unless the user pinned an exact version. Compare
versions numerically within a family. On Claude, use Fable only when the user
selects it, and default Opus to `medium` effort.

If a preset or inherited default would use an older model, set the model and
effort on a configurable agent and keep the role's limits. Start it without this
conversation's history: `fork_turns: "none"` on Codex, or any agent type except
`fork` in Claude Code. If the host cannot confirm or honor the choice, say so
and follow this workflow's fallback rules. Never downgrade silently.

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

Watch the entire export at phone size and normal speed. Listen when sound
is expected. If playback is missing or partial, mark coverage **Unverified**.

Unless the user explicitly requested slides or another format, check
that animation carries the lesson throughout. For each key explanation,
identify the action and its visible effect in playback. Block a slideshow
even if a few shots are animated. Title, caption or illustration swaps,
camera moves, transitions and decorative motion alone do not qualify.
Distinguish purposeful holds from stretches where narration or text does
all the explaining. Report the affected time range and the missing action.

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
