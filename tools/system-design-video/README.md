# System design video tools

This directory retains renderer examples, voice and alignment tools, media checks and supporting assets. Use the setup notes for [Remotion](references/rendering.md#remotion), [HyperFrames](references/rendering.md#hyperframes) or [Manim](references/rendering.md#manim) as the episode requires. The [outbox example](scripts/reference/transactional-outbox/README.md) shows a complete episode pipeline.

For new episodes, the [workshop guide](../../shared/video-production/workshop/02_WORKFLOW.md) defines the production and review steps. The [former production workflow](SKILL.md) and the approval requirements in its archived references apply when reproducing older jobs. Pin the revision your project used if it needs the original paths.

When an archived command refers to the installed skill directory or `SYSTEM_DESIGN_VIDEO_SKILL_DIR`, use the absolute path of this `tools/system-design-video` directory in your checkout.

For an existing TikTok cover receipt that records a Pillow decoder, use the [Pillow cover checker](scripts/cover_style_pillow.py) and the recorded Pillow version. Its [capture and verification commands](references/cover-style-pillow.md) reproduce the thumbnail bytes used in that receipt.
