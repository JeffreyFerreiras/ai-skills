#!/usr/bin/env python3
"""Package the committed skills as one plugin zip for upload at claude.ai/plugins."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import zipfile
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = Path("tmp/ai-skills-plugin.zip")
MANIFEST_PATH = ".claude-plugin/plugin.json"
MANIFEST = {
    "name": "ai-skills",
    "description": "Agent skills for code review, delivery, writing, learning and video production.",
}
MAXIMUM_FILES = 5000
MAXIMUM_BYTES = 200 * 1024 * 1024
FENCE_LINE = re.compile(r"^\s*```.*$", re.MULTILINE)
FLAGS = {
    "Windows commands": (
        r"(?i:\b(powershell|pwsh|winget)\b|\.ps1\b|\$env:|\bcmd(\.exe)? /c\b|\b\w+\.exe\b|\b(windll|WinDLL|ole32)\b)"
        r"|\b(Get|Set|New|Remove|Join|Resolve|Select|Copy|Move)-[A-Z][A-Za-z]+\b|\bTest-(Path|Connection)\b"
    ),
    "files on this PC": (
        r"\b[A-Z]:[\\/](?=[A-Za-z_.<]{2})|%(APPDATA|LOCALAPPDATA|USERPROFILE)%|(~|\$HOME)[\\/]\.\w"
        r"|Path\.home\(\)|expanduser|(?<![-\w])ssh (-\w|[\w.]+@)"
    ),
    "local tools": (
        r"\bgh (pr|api|auth|issue|run|repo|release|workflow)\b|\bcodex (exec|app-server|--version)"
        r"|\bopencode (run|serve)\b|\b(ffmpeg|ffprobe|cargo|mise|npm|npx)\b|\b(Bun|Deno|Node\.js)\b"
        r"|\bdotnet (build|test|restore|run)\b|\bjava -"
    ),
}


def git(root: Path, *arguments: str, data: bytes | None = None) -> bytes:
    return subprocess.run(["git", "-C", str(root), *arguments], input=data, check=True, capture_output=True).stdout


def committed_skills(root: Path) -> dict[str, tuple[int, bytes]]:
    """Read modes and contents from HEAD, so line endings and untracked files cannot leak into the zip."""
    entries = [entry.split("\t", 1) for entry in git(root, "ls-tree", "-r", "-z", "HEAD", "skills").decode().split("\0") if entry]
    output = git(root, "cat-file", "--batch", data="".join(f"{head.split()[2]}\n" for head, _ in entries).encode())
    files, offset = {}, 0
    for head, path in entries:
        end = output.index(b"\n", offset)
        size = int(output[offset:end].split()[2])
        files[path] = (int(head.split()[0], 8), output[end + 1:end + 1 + size])
        offset = end + size + 2
    return files


def validate(files: dict[str, bytes]) -> None:
    skills = {path.split("/")[1] for path in files if path.startswith("skills/")}
    missing = sorted(name for name in skills if f"skills/{name}/SKILL.md" not in files)
    if not skills or missing:
        raise ValueError(f"skill folders without SKILL.md: {', '.join(missing) or 'no skills committed'}")
    manifests = [path for path in files if path.split("/")[-1] == "plugin.json"]
    if manifests != [MANIFEST_PATH]:
        raise ValueError(f"expected only {MANIFEST_PATH}, found: {', '.join(manifests)}")
    if len(files) > MAXIMUM_FILES or sum(map(len, files.values())) > MAXIMUM_BYTES:
        raise ValueError("plugin exceeds the claude.ai limit of 5,000 files or 200 MB")


def cloud_flags(files: dict[str, bytes]) -> dict[str, dict[str, str]]:
    """Map each skill to the dependencies its Markdown and scripts mention, with one file per dependency."""
    found: dict[str, dict[str, str]] = {}
    for path, data in sorted(files.items()):
        parts = path.split("/")
        if parts[0] != "skills" or {"test", "tests"} & set(parts[2:-1]):
            continue
        if not (path.endswith((".md", ".ps1")) or "scripts" in parts[2:-1]):
            continue
        text = FENCE_LINE.sub("", data.decode("utf-8", errors="ignore"))
        for label, pattern in FLAGS.items():
            if re.search(pattern, text) or (label == "Windows commands" and path.endswith(".ps1")):
                found.setdefault(parts[1], {}).setdefault(label, "/".join(parts[2:]))
    return {name: {label: labels[label] for label in FLAGS if label in labels} for name, labels in sorted(found.items())}


def build(root: Path, output: Path) -> dict[str, bytes]:
    """Write the plugin zip, removing any earlier one first so a failed build leaves nothing to upload."""
    output.unlink(missing_ok=True)
    version = f"1.0.{git(root, 'rev-list', '--count', 'HEAD').decode().strip()}"
    manifest = (json.dumps({**MANIFEST, "version": version}, indent=2) + "\n").encode()
    entries = {MANIFEST_PATH: (0o100644, manifest), **committed_skills(root)}
    files = {path: data for path, (_, data) in entries.items()}
    validate(files)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w") as archive:
        for path, (mode, data) in entries.items():
            info = zipfile.ZipInfo(path)
            info.create_system = 3
            info.external_attr = mode << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    return files


def main(root: Path = REPOSITORY_ROOT, arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Zip path, relative to the repository")
    options = parser.parse_args(arguments)
    output = root / options.output
    try:
        files = build(root, output)
        uncommitted = git(root, "status", "--porcelain", "--", "skills").decode().strip()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
    skills = sum(path.endswith("/SKILL.md") and path.count("/") == 2 for path in files)
    version = json.loads(files[MANIFEST_PATH])["version"]
    print(f"{output}: version {version}, {skills} skills, {len(files)} files, {output.stat().st_size / 1e6:.1f} MB")
    if uncommitted:
        print(f"Not included, uncommitted changes under skills/:\n{uncommitted}")
    print("May not work in the cloud (a text scan; unlisted skills are not verified):")
    for name, labels in cloud_flags(files).items():
        print(f"  {name}: {'; '.join(f'{label} ({path})' for label, path in labels.items())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
