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
    "version": "1.0.0",
    "description": "Agent skills for code review, delivery, writing, learning and video production.",
}
MAXIMUM_FILES = 5000
MAXIMUM_BYTES = 200 * 1024 * 1024
FLAGS = {
    "Windows commands": r"```powershell|\.ps1\b|\$env:|%LOCALAPPDATA%|%USERPROFILE%",
    "files on this PC": r"~[\\/]\.(codex|claude|agents|cursor)|Path\.home\(\)|\b[A-Z]:\\|\bssh\b",
    "local tools": r"\b(gh (pr|api|auth)|codex (exec|app-server|--version)|opencode (run|serve)|ffmpeg|cargo|java -)",
}


def git(root: Path, *arguments: str, data: bytes | None = None) -> bytes:
    return subprocess.run(["git", "-C", str(root), *arguments], input=data, check=True, capture_output=True).stdout


def committed_skills(root: Path) -> dict[str, bytes]:
    """Read skill files from HEAD, so line endings and untracked files cannot leak into the zip."""
    entries = [entry.split("\t", 1) for entry in git(root, "ls-tree", "-r", "-z", "HEAD", "skills").decode().split("\0") if entry]
    output = git(root, "cat-file", "--batch", data="".join(f"{head.split()[2]}\n" for head, _ in entries).encode())
    files, offset = {}, 0
    for _, path in entries:
        end = output.index(b"\n", offset)
        size = int(output[offset:end].split()[2])
        files[path] = output[end + 1:end + 1 + size]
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


def cloud_flags(files: dict[str, bytes]) -> dict[str, list[str]]:
    """Flag skills whose instructions or scripts appear to depend on this machine."""
    found: dict[str, set[str]] = {}
    for path, data in files.items():
        parts = path.split("/")
        if parts[0] != "skills" or "tests" in parts or not (parts[-1] == "SKILL.md" or "scripts" in parts[2:-1]):
            continue
        text = data.decode("utf-8", errors="ignore")
        for label, pattern in FLAGS.items():
            if re.search(pattern, text) or (label == "Windows commands" and path.endswith(".ps1")):
                found.setdefault(parts[1], set()).add(label)
    return {name: [label for label in FLAGS if label in labels] for name, labels in sorted(found.items())}


def build(root: Path, output: Path) -> dict[str, bytes]:
    files = {MANIFEST_PATH: (json.dumps(MANIFEST, indent=2) + "\n").encode(), **committed_skills(root)}
    validate(files)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w") as archive:
        for path, data in files.items():
            archive.writestr(zipfile.ZipInfo(path), data, compress_type=zipfile.ZIP_DEFLATED)
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Zip path, relative to the repository")
    arguments = parser.parse_args()
    output = REPOSITORY_ROOT / arguments.output
    try:
        files = build(REPOSITORY_ROOT, output)
        uncommitted = git(REPOSITORY_ROOT, "status", "--porcelain", "--", "skills").decode().strip()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
    skills = sum(path.endswith("/SKILL.md") and path.count("/") == 2 for path in files)
    print(f"{output}: {skills} skills, {len(files)} files, {output.stat().st_size / 1e6:.1f} MB")
    if uncommitted:
        print(f"Not included, uncommitted changes under skills/:\n{uncommitted}")
    print("May not work in the cloud:")
    for name, labels in cloud_flags(files).items():
        print(f"  {name}: {', '.join(labels)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
