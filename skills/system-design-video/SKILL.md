---
name: system-design-video
description: Review a finished system design video for accuracy, readability, audio sync and export defects. Use only for post-render QA. Excludes planning, generation, editing and publishing.
---

# System design video QA

Review the finished export against the user's brief. If no export exists,
ask for it or report that QA is pending. Leave the video and project unchanged.

Use one fresh reviewer. If you made the cut, hand off the export, brief and
sources once. If you are the reviewer, do the checks yourself. If independent
review is unavailable, label any self-check and report the gap.

## Check the file

Use the actual export path. Measure audio only when present. Compare streams,
dimensions, duration, loudness and peaks with the brief. Flag missing narration
or unexpected sound in a silent cut.

```sh
ffprobe -v error -show_streams -show_format -of json master.mp4
ffmpeg -v error -xerror -i master.mp4 -map 0:v:0 -map "0:a?" -f null -
ffmpeg -hide_banner -i master.mp4 -vn -af ebur128=peak=true -f null -
```

## Check the lesson

Watch at phone size and listen at normal speed when sound is expected.
Explain what changed and why from the video alone. Check that explanation
against the source. Look for misleading arrows or state changes, rushed
transitions, obscured text, caption drift, clipping and speech sync problems.
Judge the opening and ending against the brief. Respect the creator's style.

## Report once

Give a short verdict. **Pass** when all applicable checks are complete and
no blocker remains. **Blocked** for a demonstrated defect. **Unverified**
when missing evidence prevents a decision. State what you watched, heard
and measured. Label sampled inspection and any gaps. A probe or stills
alone cannot establish motion or audio sync.

For each blocker give a timestamp or file measurement, the impact and the
smallest correction. Keep taste separate. Stop after reporting. If given
a revised export, check that file and revisit the affected moments.
