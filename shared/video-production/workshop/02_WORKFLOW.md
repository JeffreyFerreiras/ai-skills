# Make or revise a local video

Start from the user's topic or the next unstarted episode on the roadmap. Check the tracker and episode folder for work already underway. Reuse the current brief and project if they exist.

1. Save a compact `Episodes/<title>/Production.md` with the viewer's question, the answer, the sources that establish it, and narration paired with essential on-screen changes. Record selected assets and episode-specific choices. A brief-only request ends here. For a full-video request, continue in the same turn.
2. Inspect the series' voice, style samples, caption placement, and ending in the workshop. Follow one object through its consequential state change. Use the actual recording to time captions and visual reveals.
3. Render from the editable project. Keep existing accepted takes and masters available for scoped revisions. Recheck changed narration, timing, or visuals and the final encode. Inspect the opening, key action, caption legibility at phone size, audio level and ending. Verify the exported streams, dimensions, measured duration and full decode. A fresh viewer can help answer a specific open teaching or playback question. Report which portions you watched or heard.
4. For a full TikTok request, deliver the finished video, cover and paste-ready caption together. Put the MP4 in the user's authorized private delivery location and verify a phone-accessible link in the first handoff. If that location is unavailable, give the checked local file and say which transfer is pending. Public posting and expanded sharing need their own authorization.
5. Update the episode's brief to match the delivered cut. Record the measured runtime, variants, current master and editable project locations. Preserve an existing library master by linking its location. Record delivery, acceptance and publication only as each is verified.

The [local video toolkit](../../../tools/system-design-video/README.md) includes renderer setup, alignment tools and examples. In a workshop copied outside the repository, point this link to `tools/system-design-video/README.md` in your ai-skills checkout. Run FFprobe on the streams and FFmpeg on the full export.

```sh
ffprobe -v error -show_streams -show_format -of json "final.mp4"
ffmpeg -v error -xerror -i "final.mp4" -map 0:v -map "0:a?" -f null -
```

For NotebookLM, save a separate activation prompt and deliver the requested packet, verified uploads or checked video. Keep useful lessons in the existing workshop log when the user asks to record them.
