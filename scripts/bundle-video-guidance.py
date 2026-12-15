#!/usr/bin/env python3
"""Bundle shared video guidance into independently installable skills."""

from __future__ import annotations

import argparse
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
TOOLKIT = "tools/system-design-video"
VIDEO_SKILL = "skills/system-design-video"
VIDEO_RESOURCES = (
    "scene_bridge.py", "cover_style.py", "cover-references/manifest.json",
    "cover-references/safe-rollbacks-tiktok-cover.png", "cover-references/logical-clocks-tiktok-cover.png",
    "neon-chalk-systems.md", "cloudflare-cinematic-decomposition.md", "teaching-opening.md",
    "production-context.md", "production-preflight.md", "production_context.py", "production-lessons.md",
)
BUNDLES = {
    "skills/video-production-brief": ("Production.md",),
    "skills/notebooklm-video": ("Production.md",),
    TOOLKIT: VIDEO_RESOURCES,
    VIDEO_SKILL: ("scene_bridge.py", "neon-chalk-systems.md",
                  "cloudflare-cinematic-decomposition.md", "teaching-opening.md"),
}


def bundle(root: Path, *, check: bool = False) -> list[str]:
    """Check without writes, or update only missing/stale declared resources."""
    names = sorted({name for resources in BUNDLES.values() for name in resources})
    sources = {name: (root / "shared/video-production" / name).read_bytes() for name in names}
    problems = []
    for package, resources in BUNDLES.items():
        for name in resources:
            directory = "assets" if name == "Production.md" or name.startswith("cover-references/") else (
                "scripts" if name.endswith(".py") else "references")
            target = root / package / directory / name
            actual = target.read_bytes() if target.exists() else None
            if actual == sources[name]:
                continue
            if check:
                state = "missing" if actual is None else "stale"
                problems.append(f"{state}: {target.relative_to(root).as_posix()}")
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(sources[name])
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Detect drift without writing")
    arguments = parser.parse_args()
    try:
        problems = bundle(REPOSITORY_ROOT, check=arguments.check)
    except OSError as error:
        parser.exit(1, f"{error}\n")
    if problems:
        parser.exit(1, "\n".join(problems) + "\n")
    print("Video guidance bundles are current." if arguments.check else "Video guidance bundled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
