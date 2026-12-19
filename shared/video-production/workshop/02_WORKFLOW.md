# Make or revise a video

Start from the user's topic or the next unstarted episode on the roadmap. Check the tracker and episode folder for work already underway. Reuse the current brief and project if they exist.

## System design explainers

Use [`$system-design-video`](../../../skills/system-design-video/SKILL.md)
for this workflow. Select the newest compatible GPT model from the live host
catalog unless the user pinned a model. Give it the brief, sources, requested
assets and delivery constraints. Have the same creator save the complete illustrated
storyboard in the episode folder before rendering. For a storyboard request
alone, stop there. Otherwise continue to the cut without an approval pause
unless requested.

After export, have one fresh reviewer check the file against the brief and
sources unless the user skipped QA. For review alone, start with the existing
export. Return the requested artifacts and findings. Link the storyboard,
editable project and master in `Production.md` as applicable. Skip the general
production steps below.

## Make the local cut

1. Save a compact `Episodes/<title>/Production.md` with the viewer's question, the answer, the sources that establish it, and narration paired with essential on-screen changes. Record selected assets and episode-specific choices. A brief-only request ends here. For a full-video request, continue in the same turn.
2. Inspect the series' voice, style samples, caption placement, and ending in the workshop. Follow one object through its consequential state change. Use the actual recording to time captions and visual reveals.
3. Render from the editable project. Keep existing accepted takes and masters available for scoped revisions. Recheck changed narration, timing, or visuals and the final encode. Inspect the opening, key action, caption legibility at phone size, audio level and ending. Verify the exported streams, dimensions, measured duration and full decode. A fresh viewer can help answer a specific open teaching or playback question. Report which portions you watched or heard.
4. Update the brief with the measured runtime, variants, current master and editable project. Preserve an existing library master by linking its location. For a full TikTok, continue through delivery below.

The [local video toolkit](../../../tools/system-design-video/README.md) includes renderer setup, alignment tools and examples. In a workshop copied outside the repository, point this link to `tools/system-design-video/README.md` in your ai-skills checkout. Run FFprobe on the streams and FFmpeg on the full export.

```sh
ffprobe -v error -show_streams -show_format -of json "final.mp4"
ffmpeg -v error -xerror -i "final.mp4" -map 0:v -map "0:a?" -f null -
```

## Make the NotebookLM cut

Use the NotebookLM video skill with the same editable brief. A packet contains the exact teaching text before `## Handoff` as a separate import and an activation prompt. For upload-only, verify the manual source selection and settings or give the exact remaining steps. For generation, check the actual output against the brief before delivering it. For a full TikTok, continue below once the cut meets the brief.

## Deliver a full TikTok

Deliver the checked MP4, a 1080x1920 cover and a paste-ready caption together. Put the MP4 in the owner's authorized private location, verify the file and the owner's access, and include the phone-accessible link in the first handoff. If download or transfer fails, provide the accessible result and identify what is pending. Record current files and the verified link under `## Handoff`. Record acceptance or publication only when verified. Public posting or expanding access requires separate authorization.

For a revision, update the brief's pointer to any posting asset that a new version replaces. Keep earlier files. Record useful lessons in the existing workshop log when requested.
