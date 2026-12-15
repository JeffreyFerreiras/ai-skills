---
name: system-design-video
description: Create local code-rendered vertical system design explainer videos, including Jeffrit chalk TikTok lessons, with sourced architecture, narrated timelines and media checks. Use for animated technical lessons, not NotebookLM production packets, static diagrams or footage editing alone.
---

# System design video

One creator owns the whole cut. Honor the requested scope, style, voice and
any reserved decision. For a plan or preview stop at the requested boundary.
For a finished video go straight from the brief to a complete editable cut.

## Make it

Check the central claim against a source. Open with a visible problem. Follow
one concrete example through the change that explains the answer. Time motion
and captions to the actual recording. Preserve accepted work on revisions.

Invent a visual treatment suited to the story. No gallery or preset required.
Load only relevant references. For Neon Chalk Systems use the
[visual language](references/neon-chalk-systems.md) and [card tap](assets/style-references/extra/neon-chalk-systems/card-tap.jpg).
For 16-bit pixel art see the [depot sequence](assets/depot.svg). Use original
sprites on a consistent grid, integer scaling and expressive motion. Keep
text readable on a phone. Use series branding only where it belongs.

## Check the export

Run these on the actual export, substituting its path. For silent cuts omit
the audio measurement and confirm the intended absence of sound.

```sh
ffprobe -v error -show_streams -show_format -of json master.mp4
ffmpeg -v error -xerror -i master.mp4 -map 0:v:0 -map "0:a:0?" -f null -
ffmpeg -hide_banner -i master.mp4 -vn -af ebur128=peak=true -f null -
```

Compare dimensions, duration, streams, loudness and peaks with the brief.
Fix failed checks before review. Watch the opening, key action and ending at
phone size. Check safe areas, caption timing, clipping and speech sync by ear
where applicable. A successful decode alone cannot establish these.

## One review

Have one fresh reviewer watch the checked export with the brief. Before
explaining intent, ask what changed and why. Check the hook, factual accuracy,
visual logic, pacing, legibility and sound. Require timestamps for defects.
Separate blockers from taste. Stop on approval, even with optional suggestions.

For blockers make one targeted repair, rerun export checks and have the same
reviewer recheck affected moments. Report remaining issues instead of looping.
If review or playback is unavailable, self-check what you can and disclose gaps.

Deliver the requested cut, editable source and a short account of what passed
and what remains unverified. Keep it local unless sharing was authorized.
