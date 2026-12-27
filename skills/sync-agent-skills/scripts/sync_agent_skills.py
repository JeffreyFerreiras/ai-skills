#!/usr/bin/env python3
"""Inventory and conservative copy helper for profile-level agent skills."""

from __future__ import annotations

import argparse
import ctypes
import errno
import filecmp
import hashlib
import importlib.util
import json
import os
import queue
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import zipfile
from contextlib import contextmanager, nullcontext
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import TYPE_CHECKING, Iterable, NamedTuple
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from signed_skills import SignedFile


def adjacent_helper(name: str):
    """Bind trusted siblings before an update can move or replace this installation."""
    path = Path(__file__).resolve().with_name(f"{name}.py")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ImportError(f"Expected a regular sync helper: {path}")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load sync helper: {path}")
    helper = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(helper)
    finally:
        sys.dont_write_bytecode = previous
    return helper


signed_skills = adjacent_helper("signed_skills")
if os.name == "nt":
    windows_streams = adjacent_helper("windows_streams")
    windows_recycle = adjacent_helper("windows_recycle")


INTERESTING_SUFFIXES = {
    ".md",
    ".mdc",
    ".yaml",
    ".yml",
    ".json",
    ".toml",
}

AI_SKILLS_DEFAULT_REPO_URL = "https://github.com/JeffreyFerreiras/ai-skills.git"
SKILL_SIGNATURE_RECEIPT = ".skill-signature.json"
CACHE_DIRECTORY_SIGNATURE = b"Signature: 8a477f597d28d172789f06886806bc55"
StreamDigests = tuple[tuple[str, str], ...]
SkillTreeSignature = tuple[dict[str, tuple[str, int, StreamDigests]], dict[str, tuple[int, StreamDigests]]]

# Codex skill root, also discovered by local Cursor.
AGENTS_SKILLS_RELATIVE = Path(".agents/skills")
VSCODE_AGENTS_SKILLS_LOCATION = "~/.agents/skills"

DEFAULT_EXCLUDED_DIRS = {
    ".git",
    "__pycache__",
    "cache",
    "cacheddata",
    "code cache",
    "crashpad",
    "gpucache",
    "history",
    "logs",
    "network",
    "node_modules",
    "service worker",
    "session storage",
    "sessions",
    "userstorage",
    "workspace storage",
    "workspacestorage",
}


def home() -> Path:
    return Path.home()


def default_roots() -> dict[str, Path]:
    appdata = os.environ.get("APPDATA")
    claude_home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home() / ".claude").expanduser()
    roots = {
        "agents-skills": home() / AGENTS_SKILLS_RELATIVE,
        "claude": claude_home,
        "claude-skills": claude_home / "skills",
        "cursor-home": home() / ".cursor",
    }
    if appdata:
        roots["cursor-user"] = Path(appdata) / "Cursor" / "User"
        roots["vscode-user"] = Path(appdata) / "Code" / "User"
    return roots


def vscode_user_settings_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "Code" / "User" / "settings.json"
    return home() / "AppData" / "Roaming" / "Code" / "User" / "settings.json"


def parse_root(value: str) -> tuple[str, Path]:
    if "=" not in value:
        path = Path(value).expanduser()
        return path.name or str(path), path
    name, raw_path = value.split("=", 1)
    if not name.strip() or not raw_path.strip():
        raise argparse.ArgumentTypeError("--root must be NAME=PATH or PATH")
    return name.strip(), Path(raw_path).expanduser()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def iter_interesting_files(
    root: Path,
    max_depth: int | None = None,
    max_files: int | None = None,
    excluded_dirs: set[str] | None = None,
) -> Iterable[Path]:
    if root.is_file():
        yield root
        return
    count = 0
    excluded_dirs = excluded_dirs or set()
    for current_root, dirnames, filenames in os.walk(root):
        current_path = Path(current_root)
        dirnames[:] = [name for name in dirnames if name.lower() not in excluded_dirs]
        if max_depth is not None:
            try:
                depth = len(current_path.relative_to(root).parts)
            except ValueError:
                depth = 0
            if depth >= max_depth:
                dirnames[:] = []
            if depth > max_depth:
                continue
        for filename in filenames:
            path = current_path / filename
            if path.suffix.lower() not in INTERESTING_SUFFIXES:
                continue
            yield path
            count += 1
            if max_files is not None and count >= max_files:
                return


def inventory_roots(
    roots: dict[str, Path],
    max_depth: int | None,
    max_files: int | None,
    excluded_dirs: set[str],
) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for name, root in roots.items():
        root = root.expanduser()
        record: dict[str, object] = {
            "name": name,
            "path": str(root),
            "exists": root.exists(),
            "type": "missing",
            "files": [],
        }
        if root.is_file():
            record["type"] = "file"
        elif root.is_dir():
            record["type"] = "directory"
        if root.exists():
            files = []
            for path in iter_interesting_files(
                root,
                max_depth=max_depth,
                max_files=max_files,
                excluded_dirs=excluded_dirs,
            ):
                try:
                    stat = path.stat()
                    files.append(
                        {
                            "path": str(path),
                            "relative_path": str(path.relative_to(root)) if root.is_dir() else path.name,
                            "size": stat.st_size,
                            "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
                            "sha256": sha256_file(path),
                        }
                    )
                except OSError as exc:
                    files.append({"path": str(path), "error": str(exc)})
            record["files"] = files
        records.append(record)
    return records


def print_inventory(records: list[dict[str, object]], as_json: bool) -> None:
    if as_json:
        print(json.dumps(records, indent=2))
        return
    for record in records:
        print(f"{record['name']}: {record['path']} [{record['type']}]")
        files = record.get("files", [])
        if not files:
            continue
        for item in files:
            if "error" in item:
                print(f"  ! {item['path']}: {item['error']}")
            else:
                print(f"  - {item['relative_path']} ({item['size']} bytes, {item['modified']})")


def is_build_cache(path: Path) -> bool:
    """Recognize Python bytecode folders and folders tagged under the Cache Directory Tagging standard."""
    if not path.is_dir():
        return False
    if path.name == "__pycache__":
        return True
    tag = path / "CACHEDIR.TAG"
    if not tag.is_file():
        return False
    with tag.open("rb") as handle:
        return handle.read(len(CACHE_DIRECTORY_SIGNATURE)) == CACHE_DIRECTORY_SIGNATURE


def dotnet_products(obj: Path) -> tuple[set[str], set[str]]:
    projects = [p for p in obj.parent.iterdir() if p.suffix in {".csproj", ".fsproj", ".vbproj"} and p.is_file()]
    roots, outputs = set(), set()
    for project in projects:
        nuget = {project.name + ".nuget." + suffix for suffix in ("dgspec.json", "g.props", "g.targets")}
        assets = obj / "project.assets.json"
        if not assets.is_file() or assets.is_symlink():
            continue
        if not any((obj / name).is_file() and not (obj / name).is_symlink() for name in nuget):
            continue
        roots.update(nuget | {"project.assets.json", "project.nuget.cache"})
        outputs.update(project.stem + suffix for suffix in (
            ".AssemblyInfoInputs.cache", ".assets.cache", ".GeneratedMSBuildEditorConfig.editorconfig",
            ".genruntimeconfig.cache", ".sourcelink.json", ".dll", ".pdb", ".exe",
        ))
        outputs.update(project.name + suffix for suffix in (
            ".AssemblyReference.cache", ".CoreCompileInputs.cache", ".FileListAbsolute.txt",
            ".CopyComplete", ".Up2Date", ".BuildWithSkipAnalyzers",
        ))
        language = project.suffix.removesuffix("proj")
        outputs.update({project.stem + ".AssemblyInfo" + language, project.stem + ".GlobalUsings.g" + language})
    return roots, outputs


def generated_dotnet_file(path: Path, roots: set[str], outputs: set[str]) -> bool:
    if len(path.parts) == 1:
        return path.name in roots
    if (len(path.parts) < 3 or path.parts[0] not in {"Debug", "Release"}
            or not re.fullmatch(r"net(?:standard|coreapp)?\d+(?:\.\d+)?(?:-[\w.-]+)?", path.parts[1])):
        return False
    folders = path.parts[2:-1]
    if folders and re.fullmatch(r"(?:win|linux|osx|browser|android|ios)(?:-[\w.-]+)+", folders[0]):
        folders = folders[1:]
    if folders:
        return folders in {("ref",), ("refint",)} and path.name in outputs and path.suffix == ".dll"
    return (path.name in outputs or path.name in {"apphost", "apphost.exe"}
            or bool(re.fullmatch(r"\.NET(?:CoreApp|Standard|Framework),Version=v[\d.]+\.AssemblyAttributes\.(cs|vb|fs)",
                                 path.name)))


def tracked_obj_paths(obj: Path) -> set[Path]:
    if not any(os.path.lexists(parent / ".git") for parent in (obj, *obj.parents)):
        return set()
    tracked = subprocess.check_output(
        ["git", "-C", str(obj), "ls-files", "-z", "--cached", "--", "."], timeout=30,
        env={k: v for k, v in os.environ.items() if k not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"}},
    )
    return {Path(os.fsdecode(entry)) for entry in tracked.split(b"\0") if entry}


def dotnet_omissions(
    source: Path, target: Path, preserve_source: bool = False, managed: frozenset[str] = frozenset(),
) -> set[Path]:
    """Apply the same tracked-path exceptions to both sides of a comparison."""
    omitted = set()
    for tree, other in ((source, target), (target, source)):
        if not tree.is_dir() or (preserve_source and tree == source):
            continue
        for directory, names, _ in os.walk(tree):
            parent = Path(directory)
            names[:] = [name for name in names if not is_build_cache(parent / name)
                        and not is_redirect((parent / name).lstat())]
            if "obj" not in names:
                continue
            obj = parent / "obj"
            roots, outputs = dotnet_products(obj)
            if not roots:
                continue
            counterpart = other / obj.relative_to(tree)
            tracked = tracked_obj_paths(obj)
            if counterpart.is_dir():
                tracked.update(tracked_obj_paths(counterpart))
            for current, dirs, files in os.walk(obj, topdown=False):
                folder = Path(current)
                for name in files:
                    path = folder / name
                    relative = path.relative_to(obj)
                    if (relative not in tracked and path.relative_to(tree).as_posix() not in managed
                            and not is_redirect(path.lstat()) and path.is_file()
                            and not (preserve_source and (source / path.relative_to(tree)).exists())
                            and generated_dotnet_file(relative, roots, outputs) and not metadata(path)[1]):
                        omitted.add(path)
                if (dirs or files) and all(folder / name in omitted for name in dirs + files) and not metadata(folder)[1]:
                    omitted.add(folder)
    return omitted


def paths_identical(source: Path, target: Path, omitted: set[Path] | None = None) -> bool:
    """Compare contents, ignoring build caches that sync never copies."""
    if source.is_file() and target.is_file():
        return sha256_file(source) == sha256_file(target)
    if source.is_dir() and target.is_dir():
        if omitted is None:
            omitted = dotnet_omissions(source, target)
        comparison = filecmp.dircmp(source, target, ignore=[])
        if comparison.funny_files or comparison.common_funny:
            return False
        if not all(source / name in omitted or is_build_cache(source / name) for name in comparison.left_only):
            return False
        if not all(target / name in omitted or is_build_cache(target / name) for name in comparison.right_only):
            return False
        for name in comparison.common_files + comparison.common_dirs:
            left, right = source / name, target / name
            if (left in omitted) != (right in omitted):
                return False
            if left in omitted or is_build_cache(left) and is_build_cache(right):
                continue
            if not paths_identical(left, right, omitted):
                return False
        return True
    return False


def is_redirect(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def reject_redirects(path: Path) -> None:
    for part in (*reversed(path.parents), path):
        if part.name == "..":
            raise ValueError(f"Use a path without parent traversal: {path}")
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if is_redirect(info):
            raise ValueError(f"Refusing redirected path: {part}")


def checked_backup_root(
    profile: Path, requested: Path | None, *protected: Path, inspected: set[Path] | None = None,
) -> Path:
    root = (requested.expanduser().absolute() if requested is not None
            else profile.parent / ".sync-agent-skills-backups")
    reject_redirects(root)
    root = root.resolve()
    if root.exists() and not root.is_dir():
        raise ValueError(f"Expected a backup directory: {root}")
    codex = Path(os.environ.get("CODEX_HOME") or home() / ".codex").expanduser()
    claude = default_roots()["claude"]
    discovery = (
        home() / AGENTS_SKILLS_RELATIVE, home() / ".cursor/skills", home() / ".cursor/skills-cursor",
        home() / ".copilot/skills", home() / ".github/skills", home() / ".codex/skills", codex / "skills",
        home() / ".claude/skills", home() / ".claude/plugins", claude / "skills", claude / "plugins",
    )
    for path in (profile, *protected, *discovery):
        path = path.resolve()
        if root.is_relative_to(path) or path.is_relative_to(root):
            raise ValueError(f"Backup root {root} must not overlap {path}")
    reject_signed_ancestors(root, inspected)
    return root


def backup_identity(target: Path) -> str:
    identity = os.path.normcase(str(target))
    return hashlib.sha256(os.fsencode(identity)).hexdigest()


def backup_path(target: Path, backup_root: Path | None = None) -> Path:
    target = target.resolve()
    return checked_backup_root(target.parent, backup_root) / backup_identity(target)


def recycle_backup(path: Path) -> Path | None:
    return recycle_directory(path)


def recycle_directory(path: Path) -> Path | None:
    recycled = None
    try:
        if os.name == "nt":
            recycled = windows_recycle.recycle(path)
            if not recycled.is_dir():
                raise OSError("Windows did not return a recoverable directory")
        elif shutil.which("gio"):
            subprocess.run(["gio", "trash", "--", str(path)], check=True, timeout=120)
        else:
            raise OSError("No supported trash service")
    except (ImportError, OSError, subprocess.SubprocessError) as error:
        raise RuntimeError(f"Recoverable recycling unavailable for {path}: {error}") from error
    if os.path.lexists(path):
        raise RuntimeError(f"Could not recycle {path}")
    return recycled


def metadata(path: Path) -> tuple[int, StreamDigests]:
    return stat.S_IMODE(path.stat().st_mode), windows_streams.stream_digests(path) if os.name == "nt" else ()


def content_signature(path: Path) -> SkillTreeSignature:
    reject_redirects(path)
    if path.is_file():
        return {"": (sha256_file(path), *metadata(path))}, {}
    return skill_tree_signature(path)


def backup_record(target: Path, backup: Path, signature: SkillTreeSignature) -> bytes:
    digest = hashlib.sha256(json.dumps(signature, sort_keys=True).encode("ascii")).hexdigest()
    return json.dumps({
        "sync-agent-skills": 1, "target": os.path.normcase(str(target)),
        "backup": os.path.normcase(str(backup)), "sha256": digest,
    }, sort_keys=True).encode("ascii")


def verified_backup_exists(target: Path, backup: Path, expected: SkillTreeSignature | None = None) -> bool:
    reject_redirects(backup)
    if not backup.exists():
        return False
    marker = backup / "owner.json"
    if not backup.is_dir() or {item.name for item in backup.iterdir()} != {"owner.json", "previous"}:
        raise ValueError(f"Unrecognized backup, preserved: {backup}")
    reject_redirects(marker)
    actual = content_signature(backup / "previous")
    if (not marker.is_file() or metadata(marker)[1] or metadata(backup)[1]
            or marker.read_bytes() != backup_record(target, backup, actual)
            or expected is not None and actual != expected):
        raise ValueError(f"Unrecognized or modified backup, preserved: {backup}")
    return True


def verify_published_backup(target: Path, backup: Path, baseline: SkillTreeSignature) -> None:
    if not verified_backup_exists(target, backup, baseline):
        raise ValueError(f"Published backup is missing: {backup}")


class BackupPlan(NamedTuple):
    destination: Path
    previous: Path | None
    protected: tuple[Path, ...]
    registration: tuple[Path, bytes] | None


def location_record(target: Path, root: Path) -> bytes:
    return json.dumps({
        "sync-agent-skills-location": 1, "target": os.path.normcase(str(target)), "root": str(root),
    }, sort_keys=True).encode("ascii")


def location_name(record: bytes) -> str:
    return hashlib.sha256(record).hexdigest() + ".json"


def inspect_backup_locations(target: Path, root: Path | None, protected: tuple[Path, ...]) -> BackupPlan:
    """Resolve only recorded roots and require independent proof for every occupied slot."""
    target = target.resolve()
    profile = target.parent
    inspected = set()

    def check(folder: Path | None, *reserved: Path) -> Path:
        return checked_backup_root(profile, folder, *reserved, *protected, inspected=inspected)

    default = check(None)
    registry = check(profile.parent / ".sync-agent-skills-locations")
    destination = check(root) / backup_identity(target)
    index = registry / destination.name
    reject_redirects(index)
    roots = {default}
    if index.exists():
        if not index.is_dir() or metadata(index)[1] or not any(index.iterdir()):
            raise ValueError(f"Unrecognized backup location index: {index}")
        for entry in index.iterdir():
            reject_redirects(entry)
            if not entry.is_file() or entry.stat().st_nlink != 1 or metadata(entry)[1]:
                raise ValueError(f"Unsafe backup location record: {entry}")
            record = entry.read_bytes()
            try:
                previous_root = Path(json.loads(record)["root"])
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(f"Invalid backup location record: {entry}") from error
            if (entry.name != location_name(record) or not previous_root.is_absolute()
                    or location_record(target, previous_root) != record):
                raise ValueError(f"Invalid backup location record: {entry}")
            safe_root = check(previous_root, registry, default)
            if previous_root != safe_root or not safe_root.is_dir():
                raise ValueError(f"Cannot verify prior backup root: {previous_root}")
            roots.add(safe_root)
    registration = None
    if destination.parent not in roots:
        check(destination.parent, registry, default)
        record = location_record(target, destination.parent)
        registration = (index / location_name(record), record)
        roots.add(destination.parent)
    slots = {folder / destination.name for folder in roots}
    if any(path != other and path.is_relative_to(other) for path in slots for other in slots):
        raise ValueError(f"Overlapping backup locations for {target}")
    existing = [slot for slot in slots if verified_backup_exists(target, slot)]
    if len(existing) > 1:
        raise ValueError(f"Conflicting managed backups for {target}, preserved: {existing}")
    return BackupPlan(destination, existing[0] if existing else None, protected, registration)


def plan_backup(target: Path, root: Path | None, actions: list[str], *protected: Path) -> BackupPlan:
    plan = inspect_backup_locations(target, root, protected)
    if plan.registration:
        actions.append(f"record backup location in {plan.registration[0]}")
    if plan.previous is not None:
        actions.append(f"recycle previous backup {plan.previous}")
    actions.append(f"backup {target} to {plan.destination / 'previous'}")
    return plan


def verify_backup_plan(target: Path, plan: BackupPlan, baseline: SkillTreeSignature) -> None:
    backup = plan.destination
    verify_published_backup(target, backup, baseline)
    current = inspect_backup_locations(target, backup.parent, plan.protected)
    if current != plan._replace(previous=backup, registration=None):
        raise ValueError(f"Could not confirm the published backup location for {target}")


def rename_noreplace(source: Path, destination: Path) -> None:
    """Move a file or directory only if the destination is absent at the instant of the move."""
    if sys.platform == "win32":
        source.rename(destination)
        return
    if sys.platform == "linux":
        at_fdcwd, rename_noreplace_flag = -100, 1
        symbol = "renameat2"
        types = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
        args = (at_fdcwd, os.fsencode(source), at_fdcwd, os.fsencode(destination), rename_noreplace_flag)
    elif sys.platform == "darwin":
        rename_excl = 4
        symbol = "renamex_np"
        types = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
        args = (os.fsencode(source), os.fsencode(destination), rename_excl)
    else:
        raise OSError(errno.ENOTSUP, "Atomic no-overwrite rename unavailable", str(destination))
    move = getattr(ctypes.CDLL(None, use_errno=True), symbol, None)
    if move is None:
        raise OSError(errno.ENOTSUP, f"{symbol} unavailable", str(destination))
    move.argtypes = types
    move.restype = ctypes.c_int
    if move(*args) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(source), None, str(destination))


def save_backup(target: Path, displaced: Path, plan: BackupPlan, baseline: SkillTreeSignature) -> None:
    backup = plan.destination
    if inspect_backup_locations(target, backup.parent, plan.protected) != plan:
        raise ValueError(f"Backup locations changed during staging: {target}")
    reject_redirects(backup.parent)
    backup.parent.mkdir(parents=True, exist_ok=True)
    if plan.registration:
        entry, record = plan.registration
        reject_redirects(entry)
        entry.parent.mkdir(parents=True, exist_ok=True)
        with entry.open("xb") as output:
            output.write(record)
        if inspect_backup_locations(target, backup.parent, plan.protected) != plan._replace(registration=None):
            raise ValueError(f"Could not confirm the backup location for {target}")
    if plan.previous is not None:
        if not verified_backup_exists(target, plan.previous):
            raise ValueError(f"Previous backup disappeared: {plan.previous}")
        recycle_backup(plan.previous)
        if os.path.lexists(plan.previous):
            raise ValueError(f"Previous backup is still present: {plan.previous}")
    reject_redirects(backup.parent)
    with tempfile.TemporaryDirectory(prefix=".pending-", dir=backup.parent) as temporary:
        pending = Path(temporary)
        previous = pending / "previous"
        if displaced.is_dir():
            copy_signed_tree(displaced, previous)
        else:
            shutil.copy2(displaced, previous)
        if content_signature(previous) != baseline or content_signature(displaced) != baseline:
            raise ValueError(f"Could not back up all data: {target}")
        (pending / "owner.json").write_bytes(backup_record(target, backup, baseline))
        if os.path.lexists(backup):
            raise ValueError(f"Backup destination is occupied: {backup}")
        rename_noreplace(pending, backup)
    try:
        verify_backup_plan(target, plan, baseline)
    except (OSError, ValueError) as error:
        raise ValueError(f"Backup verification failed for {target}. Inspect {backup}. {error}") from error


def list_skills_in_root(root: Path) -> dict[str, Path]:
    """Map skill name to its directory inside root."""
    skills: dict[str, Path] = {}
    if not root.is_dir():
        return skills
    for item in root.iterdir():
        if item.is_dir() and not item.name.startswith(".") and (item / "SKILL.md").is_file():
            skills[item.name] = item
    return skills


@contextmanager
def profile_write_lock(profile_root: Path, *, existing_only: bool = False):
    profile_root = profile_root.resolve()
    lock_path = profile_root.parent / ".sync-agent-skills.lock"
    reject_signed_ancestors(lock_path.parent)
    if existing_only and not os.path.lexists(lock_path):
        yield
        return
    if not existing_only:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("r+b" if existing_only else "a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise SystemExit(f"Skill profile is locked by another operation: {profile_root}") from error
        # Closing the file releases the lock even if the sync fails.
        yield


def codex_skill_catalog(
    executable: str, codex_home: Path, workspace: Path, skill_overrides: str | None = None,
) -> dict[Path, tuple[str, bool]]:
    command = [executable, "app-server", "--listen", "stdio://"]
    if skill_overrides is not None:
        command.extend(["--config", skill_overrides])
    environment = {**os.environ, "CODEX_HOME": str(codex_home)}
    with subprocess.Popen(
        command, cwd=workspace, env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
    ) as process:
        assert process.stdin is not None and process.stdout is not None
        incoming: queue.Queue[str | None] = queue.Queue()
        output = process.stdout

        def read_output() -> None:
            try:
                for line in output:
                    incoming.put(line)
            finally:
                incoming.put(None)

        threading.Thread(target=read_output, daemon=True).start()
        deadline = time.monotonic() + 15

        def send(method: str, params: dict | None = None, request_id: int | None = None) -> None:
            request: dict[str, object] = {"method": method}
            if params is not None:
                request["params"] = params
            if request_id is not None:
                request["id"] = request_id
            process.stdin.write(json.dumps(request) + "\n")
            process.stdin.flush()

        def receive(request_id: int) -> dict:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Codex skill discovery timed out")
                try:
                    line = incoming.get(timeout=remaining)
                except queue.Empty as error:
                    raise TimeoutError("Codex skill discovery timed out") from error
                if line is None:
                    raise ValueError("Codex exited during skill discovery")
                response = json.loads(line)
                if response.get("id") == request_id:
                    if "result" not in response:
                        raise ValueError("Codex refused the skill discovery request")
                    return response["result"]

        try:
            send("initialize", {
                "clientInfo": {"name": "sync-agent-skills", "version": "1.0"},
                "capabilities": {"experimentalApi": True},
            }, 1)
            receive(1)
            send("initialized")
            send("skills/list", {"cwds": [str(workspace)], "forceReload": True}, 2)
            records = receive(2)["data"]
            if len(records) != 1 or Path(records[0]["cwd"]).resolve() != workspace:
                raise ValueError("Codex returned an unexpected skill discovery workspace")
            return {
                Path(item["path"]): (item["name"], item["enabled"] is True)
                for item in records[0]["skills"]
            }
        except (AttributeError, KeyError, TypeError) as error:
            raise ValueError("Codex returned an invalid skill discovery response") from error
        finally:
            process.kill()


def codex_profile_catalogs(codex_home: Path, shared_root: Path) -> list[dict[Path, tuple[str, bool]]]:
    executable = (shutil.which("codex.exe") if os.name == "nt" else None) or shutil.which("codex")
    if executable is None:
        raise ValueError("Codex CLI is unavailable for skill discovery")
    workspace = shared_root.parent.parent
    catalogs = [codex_skill_catalog(executable, codex_home, workspace)]
    for profile in sorted(codex_home.glob("*.config.toml")):
        if not profile.is_file():
            continue
        try:
            if overrides := codex_profile_skill_overrides(profile):
                catalogs.append(codex_skill_catalog(executable, codex_home, workspace, overrides))
        except (OSError, RuntimeError, ValueError) as error:
            raise ValueError(f"could not verify Codex profile {profile.name}: {error}") from error
    return catalogs


def codex_profile_skill_overrides(profile: Path) -> str | None:
    """Pass named-profile skill rules to app-server, which does not accept --profile."""
    with profile.open("rb") as config:
        skills = tomllib.load(config).get("skills", {})
    rules = skills.get("config", []) if isinstance(skills, dict) else None
    if not isinstance(rules, list):
        raise ValueError("invalid skills.config")
    overrides = []
    for rule in rules:
        if not isinstance(rule, dict) or not isinstance(rule.get("enabled"), bool):
            raise ValueError("invalid skills.config entry")
        fields = ["enabled = true" if rule["enabled"] else "enabled = false"]
        for key in ("name", "path"):
            if key in rule:
                selector = rule[key]
                if not isinstance(selector, str):
                    raise ValueError(f"invalid skills.config {key}")
                if key == "path":
                    # Codex resolves relative paths against the configuration file's directory.
                    selector = str((profile.parent / Path(selector).expanduser()).resolve())
                fields.append(f"{key} = {json.dumps(selector, ensure_ascii=False)}")
        overrides.append("{" + ", ".join(fields) + "}")
    return "skills.config=[" + ", ".join(overrides) + "]" if overrides else None


def retire_codex_duplicates(
    shared_root: Path,
    apply: bool,
    skill_names: Iterable[str] | None = None,
    planned_replacements: frozenset[str] = frozenset(),
) -> list[dict[str, object]]:
    codex_home = Path(os.environ.get("CODEX_HOME") or home() / ".codex").expanduser().absolute()
    legacy_root = codex_home / "skills"
    archive_root = codex_home / ".retired-profile-skills"
    shared_root = shared_root.expanduser().absolute()
    try:
        shared_root = shared_root.resolve()
        codex_home = codex_home.resolve()
        legacy_root = codex_home / "skills"
        archive_root = codex_home / ".retired-profile-skills"
        resolved_legacy = legacy_root.resolve()
        resolved_archive = archive_root.resolve()
        for root, other in (
            (shared_root, resolved_legacy), (shared_root, resolved_archive), (resolved_legacy, resolved_archive),
        ):
            if root.is_relative_to(other) or other.is_relative_to(root):
                raise ValueError(f"skill root {root} overlaps {other}")
        shared = list_skills_in_root(shared_root)
        legacy = list_skills_in_root(legacy_root)
        names = set(legacy) if skill_names is None else set(legacy).intersection(skill_names)
        catalogs = codex_profile_catalogs(codex_home, shared_root) if apply and names & shared.keys() else []
    except (OSError, RuntimeError, ValueError) as error:
        return [{
            "skill": "Codex profile", "source": str(legacy_root), "target": str(archive_root),
            "apply": apply, "changed": False, "actions": [f"kept legacy skills because cleanup failed: {error}"],
        }]

    results: list[dict[str, object]] = []
    for name in sorted(names):
        source = legacy[name]
        target = archive_root / name
        changed = False
        try:
            if target.exists():
                action = f"kept legacy skill because the archive destination already exists at {target}"
            elif not apply and (name in shared or name in planned_replacements):
                action = f"move {source} to {target} if Codex discovers the synced replacement in every profile"
                changed = True
            elif name not in shared:
                action = "kept legacy skill because the shared profile has no replacement"
            else:
                replacement = shared[name]
                if (replacement / "external-source.json").exists() or not catalogs or not all(
                    (entry := catalog.get(source / "SKILL.md")) is not None
                    and catalog.get(replacement / "SKILL.md") == (entry[0], True)
                    for catalog in catalogs
                ):
                    action = "kept legacy skill because Codex could not confirm an enabled replacement in every profile"
                else:
                    action = f"move {source} to {target}"
                    changed = True
                    if apply:
                        archive_root.mkdir(parents=True, exist_ok=True)
                        # A completed archive contains SKILL.md, so rename cannot overwrite it.
                        source.rename(target)
        except (OSError, ValueError) as error:
            action = f"kept legacy skill because cleanup failed: {error}"
            changed = False
        results.append({
            "skill": name, "source": str(source), "target": str(target),
            "apply": apply, "changed": changed, "actions": [action],
        })
    return results


def sync_skills_from_master(
    master_skills_dir: Path,
    target_root: Path,
    apply: bool = False,
    force: bool = False,
    skill_names: Iterable[str] | None = None,
    only_existing: bool = True,
    backup_root: Path | None = None,
    no_backup: bool = False,
    protected: tuple[Path, ...] = (),
) -> list[dict[str, object]]:
    """Update skills in target_root from master_skills_dir."""
    if not no_backup:
        checked_backup_root(target_root.resolve(), backup_root, master_skills_dir)
    master_skills = list_skills_in_root(master_skills_dir)
    target_skills = list_skills_in_root(target_root)
    results: list[dict[str, object]] = []

    names_to_sync = selected_skill_names(master_skills, target_skills, skill_names, only_existing)

    for name in names_to_sync:
        if name not in master_skills:
            results.append(missing_master_skill(name, target_root, apply))
            continue

        source_path = master_skills[name]
        copy_res = copy_source(
            source=source_path,
            target_root=target_root,
            target_name=name,
            apply=apply,
            force=force,
            backup_root=backup_root,
            no_backup=no_backup,
            protected=(master_skills_dir, *protected),
        )
        copy_res["skill"] = name
        results.append(copy_res)

    return results


def selected_skill_names(
    master_skills: Iterable[str], target_skills: Iterable[str],
    skill_names: Iterable[str] | None, only_existing: bool,
) -> list[str]:
    return sorted(
        set(skill_names)
        if skill_names is not None
        else (set(target_skills) if only_existing else set(master_skills))
    )


def missing_master_skill(name: str, target_root: Path, apply: bool) -> dict[str, object]:
    return {
        "skill": name, "source": None, "target": str(target_root / name),
        "apply": apply, "changed": False,
        "actions": [f"skill '{name}' not found in master skills repository"],
    }


def sync_signed_skills(args: argparse.Namespace, master: Path, target_root: Path) -> list[dict[str, object]]:
    allowed_signers = args.allowed_signers.expanduser().resolve()
    if allowed_signers.is_relative_to(master) or allowed_signers.is_relative_to(target_root):
        raise ValueError("Use an allowed signers file outside the master checkout and profile root")
    if target_root.is_relative_to(master) or master.is_relative_to(target_root):
        raise ValueError("Master checkout and profile root must not overlap")
    if any((parent / SKILL_SIGNATURE_RECEIPT).is_file() for parent in (target_root, *target_root.parents)):
        raise ValueError("Choose a profile root outside signed skill directories")
    with tempfile.TemporaryDirectory(prefix="signed-skills-") as temporary:
        staging = Path(temporary)
        snapshot = staging / "source"
        inventory = signed_skills.archive_skills(master, snapshot)
        manifest_path = args.manifest or master / signed_skills.MANIFEST_FILE
        receipts = json.loads(manifest_path.read_bytes())
        if not isinstance(receipts, dict) or receipts.keys() != inventory.keys():
            raise ValueError("Signed manifest must cover every skill in the checked-out commit")
        target_skills = list_skills_in_root(target_root)
        names = selected_skill_names(inventory, target_skills, args.skills, not args.all)
        # Verify the whole selection before touching any installations.
        for name in names:
            if name not in inventory:
                continue
            if signed_skills.verified_files(receipts[name], name, allowed_signers) != inventory[name]:
                raise ValueError(f"Signed files do not match the checked-out commit: {name}")
            if (snapshot / name / "external-source.json").exists():
                raise ValueError(f"Cannot install a signed external pointer without signed upstream files: {name}")
        return [
            install_signed_skill(args, target_root, snapshot / name, receipts[name], inventory[name], allowed_signers)
            if name in inventory else missing_master_skill(name, target_root, args.apply)
            for name in names
        ]


def install_signed_skill(
    args: argparse.Namespace, target_root: Path, source: Path, receipt: dict,
    managed: dict[str, SignedFile], allowed_signers: Path,
) -> dict[str, object]:
    name = source.name
    target = target_root / name
    actions = []
    previous = {}
    baseline = None
    receipt_name = SKILL_SIGNATURE_RECEIPT
    if os.path.lexists(target):
        baseline = skill_tree_signature(target)
        if any(path.name.casefold() == receipt_name and path.name != receipt_name for path in target.iterdir()):
            raise ValueError(f"Ambiguous installed signature path: {target}")
        if (target / receipt_name).is_dir():
            raise ValueError(f"Installed signature path is a directory: {target / receipt_name}")
    with tempfile.TemporaryDirectory(prefix="signed-skill-install-") as temporary:
        staged = Path(temporary) / name
        if baseline is not None:
            copy_signed_tree(target, staged)
            if skill_tree_signature(staged) != baseline:
                raise ValueError(f"Profile skill changed during staging: {target}")
        else:
            staged.mkdir()
        if (staged / receipt_name).is_file():
            try:
                previous = signed_skills.verified_files(
                    json.loads((staged / receipt_name).read_bytes()), name, allowed_signers,
                )
            except ValueError:
                actions.append("kept obsolete files because the previous skill signature is invalid")
        for relative_path in sorted(baseline[0] if baseline is not None else {}):
            if relative_path not in managed and relative_path in previous:
                obsolete = staged / relative_path
                digest, mode, streams = baseline[0][relative_path]
                old_file = previous[relative_path]
                mode_matches = (mode == (0o755 if old_file["executable"] else 0o644) if os.name != "nt"
                                else bool(mode & stat.S_IWRITE))
                if streams:
                    actions.append(f"kept file with Windows alternate data streams: {relative_path}")
                elif digest == old_file["sha256"] and mode_matches:
                    obsolete.unlink()
                    for folder in obsolete.parents:
                        if folder == staged or any(folder.iterdir()) or baseline[1][folder.relative_to(staged).as_posix()][1]:
                            break
                        folder.rmdir()
                    actions.append(f"prune signed file removed from source: {relative_path}")
                else:
                    actions.append(f"kept changed or read-only file removed from source: {relative_path}")
        # Refuse case aliases and directory collisions before copying a tracked file.
        staged_paths = {}
        for item in staged.rglob("*"):
            relative = item.relative_to(staged).as_posix()
            if relative.casefold() in staged_paths:
                raise ValueError(f"Conflicting local path spellings: {target / relative}")
            staged_paths[relative.casefold()] = item
        for relative_path in managed:
            destination = staged / relative_path
            for path in (destination, *destination.parents):
                if path == staged:
                    break
                existing = staged_paths.get(path.relative_to(staged).as_posix().casefold())
                if existing is not None and (
                    str(existing) != str(path) or (existing.is_dir() if path == destination else existing.is_file())
                ):
                    raise ValueError(f"Local path conflicts with signed file {relative_path}: {target}")
            destination.parent.mkdir(parents=True, exist_ok=True)
            old_entry = baseline[0].get(relative_path) if baseline is not None else None
            if old_entry is not None and old_entry[2]:
                tracked_file = managed[relative_path]
                digest, mode, _ = old_entry
                if digest == tracked_file["sha256"] and mode & stat.S_IWRITE:
                    continue
                raise ValueError(f"Cannot replace a tracked file with Windows alternate data streams: {target / relative_path}")
            remove_staged_file(destination)
            shutil.copy2(source / relative_path, destination)
        receipt_bytes = signed_skills.json_bytes(receipt)
        receipt_path = staged / receipt_name
        if not receipt_path.is_file() or receipt_path.read_bytes() != receipt_bytes:
            if baseline is not None and baseline[0].get(receipt_name, ("", 0, ()))[2]:
                raise ValueError(f"Cannot replace a receipt with Windows alternate data streams: {target / receipt_name}")
            remove_staged_file(receipt_path)
            receipt_path.write_bytes(receipt_bytes)
        staged_signature = skill_tree_signature(staged)
        changed = staged_signature != baseline
        if not changed:
            actions.insert(0, "target already has the verified files")
        elif baseline is not None and not args.force:
            changed = False
            actions = ["target differs; rerun with --force to replace", *(
                action for action in actions if action.startswith("kept ")
            )]
        else:
            backup = None
            if baseline is not None and not args.no_backup:
                root = checked_backup_root(target_root, args.backup_root, args.master.expanduser())
                backup = plan_backup(target, root, actions, args.master.expanduser(),
                                     *(profile.expanduser() for profile in args.target_root))
            actions.insert(0, f"install verified files in {target}")
            if baseline is not None:
                actions.append("recycle the rollback copy after verification")
            if args.apply:
                publish_signed_skill(staged, target, baseline, backup, staged_signature)
    result = {
        "skill": name, "source": str(args.master.expanduser().resolve() / "skills" / name),
        "target": str(target), "apply": args.apply, "changed": changed, "actions": actions,
    }
    return result


def remove_staged_file(path: Path) -> None:
    if path.is_file():
        if os.name == "nt":
            path.chmod(stat.S_IWRITE)
        path.unlink()


def skill_tree_signature(root: Path) -> SkillTreeSignature:
    files, directories = signed_skills.regular_tree(root)
    return {
        name: (signed_skills.file_digest(path), *metadata(path))
        for name, path in files.items()
    }, {name: metadata(root / name) for name in sorted(directories | {""})}


def copy_signed_tree(source: Path, target: Path) -> None:
    if os.name != "nt":
        shutil.copytree(source, target, symlinks=True)
        return

    shutil.copytree(source, target, symlinks=True)
    windows_streams.copy_directory_streams(source, target)


def publish_signed_skill(
    staged: Path, target: Path, baseline: SkillTreeSignature | None, backup: BackupPlan | Path | None,
    staged_signature: SkillTreeSignature | None = None,
) -> None:
    if staged_signature is None:
        staged_signature = skill_tree_signature(staged)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".signed-skill-", dir=target.parent) as temporary:
        incoming = Path(temporary) / "incoming"
        copy_signed_tree(staged, incoming)
        if skill_tree_signature(incoming) != staged_signature:
            raise ValueError(f"Could not copy all staged skill data: {target}")
        publish_replacement(incoming, target, baseline, backup)


def publish_replacement(
    incoming: Path, target: Path, baseline: SkillTreeSignature | None, backup: BackupPlan | Path | None,
) -> None:
    if isinstance(backup, Path):
        planned = inspect_backup_locations(target, backup.parent, ())
        if planned.destination != backup:
            raise ValueError(f"Unexpected backup destination: {backup}")
        backup = planned
    transaction = Path(tempfile.mkdtemp(prefix=".sync-rollback-", dir=target.parent))
    displaced = transaction / "previous"
    rollback_ready = False
    installed = False
    try:
        if baseline is not None:
            rename_noreplace(target, displaced)
            rollback_ready = True
            if content_signature(displaced) != baseline:
                raise ValueError(f"Profile skill changed during staging: {target}")
            if backup is not None:
                save_backup(target, displaced, backup, baseline)
                if content_signature(displaced) != baseline:
                    raise ValueError(f"Profile skill changed during backup: {target}")
        if os.path.lexists(target):
            raise ValueError(f"Target appeared during replacement: {target}")
        rename_noreplace(incoming, target)
        installed = True
    finally:
        if rollback_ready and not installed:
            try:
                if os.path.lexists(target):
                    raise FileExistsError(target)
                rename_noreplace(displaced, target)
            except OSError as error:
                raise RuntimeError(f"Restore the previous target from {displaced}") from error
        if installed and rollback_ready:
            recycle_rollback(transaction, target, baseline, backup)
        else:
            transaction.rmdir()


def verify_rollback(transaction: Path, baseline: SkillTreeSignature) -> None:
    reject_redirects(transaction)
    if ({item.name for item in transaction.iterdir()} != {"previous"} or metadata(transaction)[1]
            or content_signature(transaction / "previous") != baseline):
        raise ValueError(f"Rollback data changed during publication: {transaction}")


def recycle_rollback(
    transaction: Path, target: Path, baseline: SkillTreeSignature, backup: BackupPlan | None,
) -> None:
    """Keep writes made after verification recoverable by recycling the entire transaction."""
    recovery = transaction / "previous"
    try:
        verify_rollback(transaction, baseline)
        if backup is not None:
            verify_backup_plan(target, backup, baseline)
        recycled = recycle_directory(transaction)
        if recycled is not None:
            recovery = recycled / "previous"
            verify_rollback(recycled, baseline)
        if backup is not None:
            verify_backup_plan(target, backup, baseline)
    except (OSError, ValueError, RuntimeError) as error:
        location = str(recovery) if os.path.lexists(recovery) else f"system trash for {transaction.name}"
        raise RuntimeError(
            f"Installed {target} but stopped rollback cleanup. Inspect {location}. {error}"
        ) from error


def run_git(*arguments: str) -> str:
    result = subprocess.run(
        ["git", *arguments], capture_output=True, text=True, timeout=120,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    if result.returncode:
        raise RuntimeError(f"External skill Git operation failed: {arguments[0]}")
    return result.stdout.strip()


def skill_frontmatter(directory: Path) -> str:
    skill_text = (directory / "SKILL.md").read_text(encoding="utf-8-sig")
    frontmatter = re.match(r"\A---\s*\n(.*?)\n---(?:\s|$)", skill_text, re.DOTALL)
    return frontmatter[1] if frontmatter else ""


def skill_name(directory: Path) -> str | None:
    name_match = re.search(r"^name:\s*([^\n]+)$", skill_frontmatter(directory), re.MULTILINE)
    return name_match[1].strip().strip("\"'") if name_match else None


def resolve_external_skill(source: Path, destination: Path) -> dict[str, str]:
    """Materialize one upstream commit without checking out or executing its code."""
    manifest = json.loads((source / "external-source.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("management") != "external":
        raise ValueError("external-source.json must declare management=external")
    repository = manifest.get("repository")
    if not isinstance(repository, str):
        raise ValueError("External skill repository must be an HTTPS URL")
    url = urlsplit(repository)
    if (url.scheme != "https" or not url.hostname or url.username or url.password
            or url.query or url.fragment or any(c.isspace() for c in repository)):
        raise ValueError("External skill repository must be an HTTPS URL without credentials")
    required = manifest.get("required_files")
    if not isinstance(required, list) or not required:
        raise ValueError("External skill must declare required_files")
    for name in required:
        if (not isinstance(name, str) or not name or "\\" in name or ":" in name
                or PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts):
            raise ValueError("External required_files must stay inside the skill")
    revision = manifest.get("revision")
    if revision is None:
        head = run_git("ls-remote", "--", repository, "HEAD").split()
        revision = head[0] if head else ""
    if not isinstance(revision, str) or not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", revision):
        raise ValueError("External revision must resolve to a full Git commit hash")
    with tempfile.TemporaryDirectory(prefix="skill-upstream-") as temporary:
        checkout = Path(temporary) / "repository.git"
        archive = Path(temporary) / "skill.zip"
        run_git("init", "--bare", str(checkout))
        run_git("-C", str(checkout), "fetch", "--depth=1", "--no-tags", "--", repository, revision)
        actual = run_git("-C", str(checkout), "rev-parse", "FETCH_HEAD^{commit}")
        if actual.lower() != revision.lower():
            raise ValueError("External checkout does not match the resolved commit")
        run_git("-C", str(checkout), "archive", "--format=zip", f"--output={archive}", actual)
        destination.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive) as contents:
            for entry in contents.infolist():
                path = PurePosixPath(entry.filename)
                if (path.is_absolute() or ".." in path.parts or "\\" in entry.filename
                        or ":" in entry.filename or not path.parts
                        or any(is_reserved_windows_name(part) or part != part.rstrip(" .")
                               for part in path.parts)):                    raise ValueError("External archive path escapes the skill")
                # These install repository development skills, not runtime dependencies.
                if (path.parts[0] in {".git", ".agents", ".cursor", ".codex", ".claude"}
                        or path.parts[:2] == (".github", "skills")
                        or "__pycache__" in path.parts):
                    continue
                if stat.S_ISLNK(entry.external_attr >> 16):
                    raise ValueError("External archive contains an unsupported symlink")
                target = destination.joinpath(*path.parts)
                if entry.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with contents.open(entry) as incoming, target.open("wb") as outgoing:
                        shutil.copyfileobj(incoming, outgoing)
                    if os.name != "nt":
                        target.chmod(0o755 if entry.external_attr >> 16 & 0o111 else 0o644)
    if (destination / "external-source.json").exists():
        raise ValueError("External source resolved to another pointer, not a full skill")
    if not (destination / "SKILL.md").is_file():
        raise ValueError("External source has no SKILL.md")
    if skill_name(destination) != source.name:
        raise ValueError("External skill name does not match the master pointer")
    missing = [name for name in required if not (destination / name).exists()]
    if missing:
        raise ValueError(f"External source is missing required resources: {', '.join(missing)}")
    provenance = {"repository": repository, "revision": actual}
    (destination / ".skill-source.json").write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    return provenance


def is_reserved_windows_name(name: str) -> bool:
    stem = name.split(".", 1)[0].upper()
    if stem in {"CON", "PRN", "AUX", "NUL"}:
        return True
    if len(stem) == 4 and stem[:3] in {"COM", "LPT"} and stem[3] in "123456789":
        return True
    return False


def is_receipt_name(name: str) -> bool:
    return name.rstrip(" .").casefold() == SKILL_SIGNATURE_RECEIPT


def reject_signed_ancestors(path: Path, inspected: set[Path] | None = None) -> None:
    for parent in (path, *path.parents):
        if inspected is not None:
            if parent in inspected:
                continue
            inspected.add(parent)
        if parent.is_dir() and any(is_receipt_name(name) for name in os.listdir(parent)):
            raise ValueError(f"{parent} requires signed sync with --allowed-signers")


def find_receipt(path: Path, ancestors: frozenset[Path] = frozenset()) -> Path | None:
    """Check the tree that copytree would copy, including linked directories."""
    if is_receipt_name(path.name):
        return path
    if path.is_dir():
        resolved = path.resolve()
        if is_receipt_name(resolved.name):
            return path
        if resolved in ancestors:
            raise ValueError(f"Directory cycle in skill tree: {path}")
        for child in path.iterdir():
            if receipt := find_receipt(child, ancestors | {resolved}):
                return receipt
    elif path.is_symlink() and is_receipt_name(path.resolve().name):
        return path
    return None


def names_to_omit(
    directory: str, names: list[str], omit_root: Path | None = None, generated: set[Path] | None = None,
) -> list[str]:
    """Omit build caches from a copy and reject installed signature receipts."""
    omitted = []
    for name in names:
        child = Path(directory) / name
        if is_receipt_name(name):
            if omit_root == Path(directory):
                omitted.append(name)
                continue
            raise ValueError(f"Installed signature receipts cannot be copied by unsigned sync: {child}")
        if is_receipt_name(child.resolve().name):
            raise ValueError(f"Installed signature receipts cannot be copied by unsigned sync: {child}")
        if is_build_cache(child) or generated and child in generated:
            omitted.append(name)
    return omitted


def export_omissions(source: Path, target: Path) -> set[Path]:
    """Use receipt entries only to retain additional files during unsigned export."""
    receipt = source / SKILL_SIGNATURE_RECEIPT
    if not receipt.is_file():
        return dotnet_omissions(source, target)
    try:
        files = json.loads(receipt.read_bytes())["manifest"]["files"]
    except (ValueError, TypeError, KeyError):
        return set()
    if not isinstance(files, dict):
        return set()
    return dotnet_omissions(source, target, managed=frozenset(files))


def checked_copy_paths(source: Path, target_root: Path, target_name: str | None) -> tuple[Path, Path, Path]:
    name = target_name if target_name is not None else source.name
    if (not name or name in {".", ".."} or name != name.rstrip(" .")
            or any(character in name for character in '/\\:<>"|?*')
            or any(ord(character) < 32 for character in name) or is_reserved_windows_name(name)):
        raise ValueError("target name must be a single non-reserved filename")
    if is_receipt_name(name) or is_receipt_name(source.name):
        raise ValueError("Installed signature receipts cannot be copied by unsigned sync")
    source = source.expanduser().resolve()
    reject_redirects(target_root.expanduser().absolute() / name)
    target_root = target_root.expanduser().resolve()
    target = target_root / name
    resolved_target = target.resolve()
    if not resolved_target.is_relative_to(target_root) or resolved_target == target_root:
        raise ValueError("target must stay strictly inside target root")
    if source != resolved_target and (source.is_relative_to(resolved_target) or resolved_target.is_relative_to(source)):
        raise ValueError("source and target trees must not overlap")
    if not source.exists():
        raise FileNotFoundError(f"source does not exist: {source}")
    reject_signed_ancestors(resolved_target)
    return source, target, resolved_target


def preflight_settings(source: Path, target_root: Path, target_name: str | None) -> None:
    source, target, _ = checked_copy_paths(source, target_root, target_name)
    if target.is_dir() and source.is_dir() and not (source / "external-source.json").is_file():
        installed_settings(source, target)


def copy_source(source: Path, target_root: Path, target_name: str | None, apply: bool, force: bool,
                backup_root: Path | None = None, no_backup: bool = False, *,
                strip_install_receipt: bool = False, protected: tuple[Path, ...] = ()) -> dict[str, object]:
    source, target, resolved_target = checked_copy_paths(source, target_root, target_name)
    target_root, name = target.parent, target.name
    protected = (source, *protected)
    if receipt := find_receipt(resolved_target):
        raise ValueError(f"{receipt.parent} requires signed sync with --allowed-signers")
    if no_backup and backup_root is not None:
        raise ValueError("--no-backup and --backup-root cannot be combined")
    if not no_backup:
        backup_root = checked_backup_root(target_root, backup_root, source)
    if strip_install_receipt:
        if not source.is_dir() or not (source / "SKILL.md").is_file():
            raise ValueError("--strip-install-receipt requires a skill directory")
        for child in source.iterdir():
            if not is_receipt_name(child.name) and (receipt := find_receipt(child)):
                raise ValueError(f"Installed signature receipts cannot be copied by unsigned sync: {receipt}")
        with tempfile.TemporaryDirectory(prefix="export-skill-") as temporary:
            exported = Path(temporary) / name
            generated = export_omissions(source, target)

            def omit_receipt(directory: str, names: list[str]) -> list[str]:
                return names_to_omit(directory, names, omit_root=source, generated=generated)

            shutil.copytree(source, exported, ignore=omit_receipt)
            result = copy_unsigned_content(exported, target_root, target, apply, force, backup_root, no_backup,
                                           preserve_source=True, protected=protected)
            result["source"] = str(source)
            result["actions"].insert(0, f"export {source} without its installed signature receipt")
        return result
    if source.is_dir() and (source / "external-source.json").is_file():
        if receipt := find_receipt(source):
            raise ValueError(f"Installed signature receipts cannot be copied by unsigned sync: {receipt}")
        if source == resolved_target:
            raise ValueError("Cannot replace the canonical pointer with its resolved installation")
        with tempfile.TemporaryDirectory(prefix="resolved-skill-") as temporary:
            resolved = Path(temporary) / name
            provenance = resolve_external_skill(source, resolved)
            result = copy_unsigned_content(resolved, target_root, target, apply, force, backup_root, no_backup,
                                           preserve_source=True, protected=protected)
            result["source"] = str(source)
            result["external_source"] = provenance
            result["actions"].insert(0, f"resolved {provenance['repository']} at {provenance['revision']}")
        return result
    return copy_unsigned_content(source, target_root, target, apply, force, backup_root, no_backup, protected=protected)


def reject_nonfinite_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant: {value}")


def installed_settings(source: Path, target: Path) -> dict[Path, tuple[bytes, int]]:
    """Retain only unambiguous data files found exclusively in an ordinary installed skill."""
    if not (source / "SKILL.md").is_file() or not (target / "SKILL.md").is_file():
        return {}
    known = {"state", "state.json", "settings.json", "preferences.json"}
    incoming = {item.name for item in source.iterdir()}
    retained = {}
    for path in target.iterdir():
        name = path.name.rstrip(" .").casefold()
        if name not in known:
            continue
        matches = {item for item in incoming if item.rstrip(" .").casefold() == name}
        source_wins = matches == {path.name} and path.is_file() == (source / path.name).is_file()
        if source_wins and (name == "state" or not path.is_file()):
            continue
        if not source_wins and (matches or name != path.name):
            raise ValueError(f"Ambiguous runtime settings path: {path}")
        info = path.lstat()
        if (is_redirect(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or info.st_mode & 0o111 or metadata(path)[1]):
            raise ValueError(f"Unsafe runtime settings file: {path}")
        data = path.read_bytes()
        try:
            text = data.decode("utf-8-sig")
            if name == "state":
                if not re.fullmatch(r"[\w .-]*\r?\n?", text):
                    raise ValueError("Expected a single plain-text state value")
            elif not isinstance(json.loads(text, parse_constant=reject_nonfinite_constant), dict):
                raise ValueError("Expected a settings object")
        except ValueError as error:
            raise ValueError(f"Unsafe runtime settings content: {path}") from error
        if not source_wins:
            retained[path] = data, stat.S_IMODE(info.st_mode)
    return retained


def copy_unsigned_content(
    source: Path, target_root: Path, target: Path, apply: bool, force: bool,
    backup_root: Path | None, no_backup: bool, *, preserve_source: bool = False,
    protected: tuple[Path, ...] = (),
) -> dict[str, object]:
    if receipt := find_receipt(source):
        raise ValueError(f"Installed signature receipts cannot be copied by unsigned sync: {receipt}")
    result = {
        "source": str(source), "target": str(target), "apply": apply, "changed": False, "actions": [],
    }
    if not target_root.exists():
        result["actions"].append(f"create directory {target_root}")
        if apply:
            target_root.mkdir(parents=True, exist_ok=True)
    target_exists = os.path.lexists(target)
    baseline = content_signature(target) if target_exists and apply and force else None
    settings = installed_settings(source, target) if target_exists and not preserve_source else {}
    generated = dotnet_omissions(source, target, preserve_source)
    if target_exists and paths_identical(source, target, generated | set(settings)):
        result["actions"].append("target already matches source")
        return result
    backup = None
    if target_exists:
        if not force:
            result["actions"].append("target differs; rerun with --force to replace")
            return result
        for path in sorted(settings):
            result["actions"].append(f"preserve installed settings {path}")
        if no_backup:
            result["actions"].append(f"replace {target} without a managed backup")
        else:
            backup = plan_backup(target, backup_root, result["actions"], *protected)
    result["actions"].append(f"copy {source} to {target}")
    if target_exists:
        result["actions"].append("recycle the rollback copy after verification")
    result["changed"] = True
    if apply:
        with tempfile.TemporaryDirectory(prefix=".unsigned-skill-", dir=target_root) as temporary:
            staging = Path(temporary)
            incoming = staging / "incoming"
            if source.is_dir():
                shutil.copytree(source, incoming, ignore=lambda directory, names: names_to_omit(
                    directory, names, generated=generated,
                ))
            else:
                shutil.copy2(source, incoming)
            for path, (data, mode) in settings.items():
                if baseline[0].get(path.name) != (hashlib.sha256(data).hexdigest(), mode, ()):
                    raise ValueError(f"Runtime settings changed during staging: {path}")
                destination = incoming / path.name
                with destination.open("xb") as output:
                    output.write(data)
                destination.chmod(mode)
            if receipt := find_receipt(incoming):
                raise ValueError(f"Installed signature receipts cannot be copied by unsigned sync: {receipt}")
            if receipt := find_receipt(target):
                raise ValueError(f"{receipt.parent} requires signed sync with --allowed-signers")
            publish_replacement(incoming, target, baseline, backup)
    return result


def strip_json_comments(text: str) -> str:
    """Remove JSON line and block comments while preserving quoted strings."""
    result: list[str] = []
    index = 0
    in_string = False
    escaped = False
    while index < len(text):
        character = text[index]
        if in_string:
            result.append(character)
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            index += 1
            continue
        if character == '"':
            in_string = True
            result.append(character)
            index += 1
            continue
        next_character = text[index + 1] if index + 1 < len(text) else ""
        if character == "/" and next_character == "/":
            index += 2
            while index < len(text) and text[index] not in "\r\n":
                index += 1
            continue
        if character == "/" and next_character == "*":
            index += 2
            while index + 1 < len(text) and text[index : index + 2] != "*/":
                if text[index] in "\r\n":
                    result.append(text[index])
                index += 1
            index = min(index + 2, len(text))
            continue
        result.append(character)
        index += 1
    return "".join(result)


def strip_trailing_commas(text: str) -> str:
    """Remove trailing JSON commas while preserving quoted strings."""
    result: list[str] = []
    index = 0
    in_string = False
    escaped = False
    while index < len(text):
        character = text[index]
        if in_string:
            result.append(character)
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            index += 1
            continue
        if character == '"':
            in_string = True
            result.append(character)
            index += 1
            continue
        if character == ",":
            lookahead = index + 1
            while lookahead < len(text) and text[lookahead].isspace():
                lookahead += 1
            if lookahead < len(text) and text[lookahead] in "}]":
                index += 1
                continue
        result.append(character)
        index += 1
    return "".join(result)


def load_json_object(path: Path) -> tuple[dict[str, object], bool]:
    if not path.exists():
        return {}, False
    raw = path.read_text(encoding="utf-8")
    is_jsonc = False
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        data = json.loads(strip_trailing_commas(strip_json_comments(raw)))
        is_jsonc = True
    if not isinstance(data, dict):
        raise ValueError(f"expected JSON object in {path}")
    return data, is_jsonc


def write_json_object(path: Path, data: dict[str, object], baseline: SkillTreeSignature | None) -> None:
    path = path.absolute()
    reject_redirects(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = backup_path(path) if baseline is not None else None
    with tempfile.TemporaryDirectory(prefix=".settings-", dir=path.parent) as temporary:
        incoming = Path(temporary) / "incoming"
        if baseline is not None:
            shutil.copy2(path, incoming)
        with incoming.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, indent=4)
            handle.write("\n")
        publish_replacement(incoming, path, baseline, backup)


def doctor_vscode(settings_path: Path | None, apply: bool) -> dict[str, object]:
    settings_path = (settings_path or vscode_user_settings_path()).expanduser()
    settings_exists = os.path.lexists(settings_path)
    baseline = content_signature(settings_path) if settings_exists and apply else None
    settings, settings_is_jsonc = load_json_object(settings_path) if settings_exists else ({}, False)
    locations = settings.get("chat.agentSkillsLocations")
    if not isinstance(locations, dict):
        locations = {}

    desired = dict(settings)
    desired["chat.useAgentSkills"] = True
    desired["github.copilot.chat.skillTool.enabled"] = True
    desired["chat.agentSkillsLocations"] = {**locations, VSCODE_AGENTS_SKILLS_LOCATION: True}

    issues = []
    if not shutil.which("code"):
        issues.append("VS Code CLI 'code' is not on PATH")
    if settings.get("chat.useAgentSkills") is not True:
        issues.append("chat.useAgentSkills is not true")
    if settings.get("github.copilot.chat.skillTool.enabled") is not True:
        issues.append("github.copilot.chat.skillTool.enabled is not true")
    if locations.get(VSCODE_AGENTS_SKILLS_LOCATION) is not True:
        issues.append(f"chat.agentSkillsLocations does not include {VSCODE_AGENTS_SKILLS_LOCATION}")

    changed = desired != settings
    actions = []
    if changed:
        actions.append(f"update {settings_path}")
        if settings_exists and not settings_is_jsonc:
            plan_backup(settings_path.resolve(), None, actions)
            actions.append("recycle the rollback copy after verification")
        if settings_is_jsonc:
            actions.append("preserve JSONC comments and trailing commas with a manual or JSONC-aware edit")
        if apply:
            if settings_is_jsonc:
                raise ValueError(
                    f"refusing to rewrite JSONC settings as strict JSON: {settings_path}; "
                    "apply the reported settings with a JSONC-aware editor"
                )
            write_json_object(settings_path, desired, baseline)
    else:
        actions.append(f"VS Code agent skill settings already include {VSCODE_AGENTS_SKILLS_LOCATION}")

    return {
        "settings_path": str(settings_path),
        "settings_exists": settings_exists,
        "settings_is_jsonc": settings_is_jsonc,
        "code_cli_found": shutil.which("code") is not None,
        "issues": issues,
        "apply": apply,
        "changed": changed,
        "actions": actions,
        "effective_agent_skills_locations": desired["chat.agentSkillsLocations"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    inventory_parser = subparsers.add_parser("inventory", help="Inventory profile-level agent files")
    inventory_parser.add_argument("--root", action="append", type=parse_root, help="Additional or replacement root as NAME=PATH")
    inventory_parser.add_argument("--json", action="store_true", help="Print JSON")
    inventory_parser.add_argument("--max-depth", type=int, default=5, help="Maximum directory depth to scan; default: 5")
    inventory_parser.add_argument("--max-files", type=int, default=500, help="Maximum matching files per root; default: 500")
    inventory_parser.add_argument(
        "--include-noisy-dirs",
        action="store_true",
        help="Include cache/history/storage directories that are skipped by default",
    )

    sync_parser = subparsers.add_parser("sync", help="Copy a source file or folder into a target root")
    sync_parser.add_argument("--source", required=True, type=Path)
    sync_parser.add_argument("--target-root", required=True, type=Path)
    sync_parser.add_argument("--target-name", help="Override target file or folder name")
    sync_parser.add_argument("--apply", action="store_true", help="Perform changes; default is dry-run")
    sync_parser.add_argument("--force", action="store_true", help="Replace differing target after backing it up")
    sync_parser.add_argument("--json", action="store_true", help="Print JSON")
    sync_parser.add_argument("--backup-root", type=Path, help="Store recoverable backups outside discovery roots")
    sync_parser.add_argument("--no-backup", action="store_true", help="Skip the managed backup and recycle the rollback copy")
    sync_parser.add_argument("--strip-install-receipt", action="store_true",
                             help="Export a skill for publication without its installed signature receipt")

    vscode_parser = subparsers.add_parser("doctor-vscode", help="Check VS Code agent skill discovery settings")
    vscode_parser.add_argument("--settings", type=Path, help="Path to VS Code settings.json; default is user profile")
    vscode_parser.add_argument("--apply", action="store_true", help="Update settings.json after backing it up")
    vscode_parser.add_argument("--json", action="store_true", help="Print JSON")

    sync_from_master_parser = subparsers.add_parser(
        "sync-from-master",
        help="Update installed user-profile skills from the master skills repository",
    )
    sync_from_master_parser.add_argument(
        "--master",
        type=Path,
        required=True,
        help="Path to master skills repository (checkout of ai-skills)",
    )
    sync_from_master_parser.add_argument(
        "--target-root",
        type=Path,
        action="append",
        required=True,
        help="User-profile skill directory to update (can be specified multiple times)",
    )
    sync_from_master_parser.add_argument(
        "--skill",
        action="append",
        dest="skills",
        help="Specific skill name(s) to sync (default: sync all installed or existing skills in target)",
    )
    sync_from_master_parser.add_argument(
        "--all",
        action="store_true",
        help="Install all master skills, not just currently existing skills in target",
    )
    sync_from_master_parser.add_argument("--apply", action="store_true", help="Perform changes; default is dry-run")
    sync_from_master_parser.add_argument("--force", action="store_true", help="Replace differing target after backing it up")
    sync_from_master_parser.add_argument("--json", action="store_true", help="Print JSON")
    sync_from_master_parser.add_argument("--backup-root", type=Path, help="Store recoverable backups outside discovery roots")
    sync_from_master_parser.add_argument("--no-backup", action="store_true", help="Skip the managed backup and recycle the rollback copy")
    sync_from_master_parser.add_argument("--allowed-signers", type=Path, help="Trusted OpenSSH allowed signers file for signed sync")
    sync_from_master_parser.add_argument("--manifest", type=Path, help="Signed manifest path (default: .skill-signatures.json in master)")

    sign_parser = subparsers.add_parser("sign-skills", help="Sign every skill in the source checkout's committed tree")
    sign_parser.add_argument("--master", type=Path, required=True, help="Path to the source repository checkout")
    sign_parser.add_argument("--signing-key", type=Path, required=True, help="OpenSSH signing key")
    sign_parser.add_argument("--output", type=Path, required=True, help="Write the signed manifest to a new file")

    cleanup_parser = subparsers.add_parser(
        "cleanup-codex-duplicates", help="Archive legacy Codex skills that have a same-named shared replacement",
    )
    cleanup_parser.add_argument("--apply", action="store_true", help="Perform changes; default is dry-run")
    cleanup_parser.add_argument("--json", action="store_true", help="Print JSON")

    args = parser.parse_args()
    if args.command == "sign-skills":
        with tempfile.TemporaryDirectory(prefix="sign-skills-") as temporary:
            inventory = signed_skills.archive_skills(args.master.expanduser().resolve(), Path(temporary) / "skills")
            receipts = {
                name: signed_skills.sign_skill(name, files, args.signing_key.expanduser().resolve())
                for name, files in inventory.items()
            }
        with args.output.expanduser().open("xb") as manifest:
            manifest.write(signed_skills.json_bytes(receipts))
        print(f"Signed {len(receipts)} skills in {args.output}")
        return 0
    if args.command == "inventory":
        roots = dict(args.root) if args.root else default_roots()
        excluded_dirs = set() if args.include_noisy_dirs else DEFAULT_EXCLUDED_DIRS
        records = inventory_roots(roots, max_depth=args.max_depth, max_files=args.max_files, excluded_dirs=excluded_dirs)
        print_inventory(records, args.json)
        return 0

    if args.command == "sync":
        reject_redirects(args.target_root.expanduser().absolute())
        if args.apply and not args.strip_install_receipt:
            with profile_write_lock(args.target_root.expanduser(), existing_only=True):
                preflight_settings(args.source, args.target_root, args.target_name)
        with profile_write_lock(args.target_root.expanduser()) if args.apply else nullcontext():
            result = copy_source(args.source, args.target_root, args.target_name, args.apply, args.force,
                                 args.backup_root, args.no_backup, strip_install_receipt=args.strip_install_receipt)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            for action in result["actions"]:
                prefix = "would " if not args.apply and not action.startswith("target already") else ""
                print(prefix + action)
        return 0

    if args.command == "doctor-vscode":
        result = doctor_vscode(args.settings, args.apply)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print(f"settings: {result['settings_path']}")
            print(f"code CLI found: {result['code_cli_found']}")
            if result["issues"]:
                print("issues:")
                for issue in result["issues"]:
                    print(f"  - {issue}")
            else:
                print("issues: none")
            for action in result["actions"]:
                prefix = "" if args.apply or action.startswith("VS Code") else "would "
                print(prefix + action)
        return 0

    if args.command in {"sync-from-master", "cleanup-codex-duplicates"}:
        shared_root = home() / AGENTS_SKILLS_RELATIVE
        if args.command == "cleanup-codex-duplicates":
            with profile_write_lock(shared_root) if args.apply else nullcontext():
                all_results = retire_codex_duplicates(shared_root, args.apply)
            print_sync_results(all_results, args.apply, args.json)
            return 0

        master_path = args.master.expanduser().resolve()
        if args.no_backup and args.backup_root:
            parser.error("--no-backup and --backup-root cannot be combined")
        if args.manifest and not args.allowed_signers:
            parser.error("--manifest requires --allowed-signers")
        master_skills_dir = master_path / "skills" if (master_path / "skills").is_dir() else master_path
        if not master_skills_dir.is_dir():
            raise FileNotFoundError(f"master skills directory not found at {master_skills_dir}")

        for target in args.target_root:
            reject_redirects(target.expanduser().absolute())
        target_roots = [target.expanduser().resolve() for target in args.target_root]
        if args.apply and not args.allowed_signers:
            sources = list_skills_in_root(master_skills_dir)
            for target_root in target_roots:
                with profile_write_lock(target_root, existing_only=True):
                    existing = {item.name for item in target_root.iterdir()} if target_root.is_dir() else set()
                    selected = selected_skill_names(sources, existing, args.skills, not args.all)
                    for name in selected:
                        if name in sources:
                            preflight_settings(sources[name], target_root, name)
        all_results = []
        for target_root in target_roots:
            is_shared_profile = target_root == shared_root.resolve()
            with profile_write_lock(target_root) if args.apply else nullcontext():
                if target_root == target_roots[0] and not args.no_backup:
                    for profile in target_roots:
                        checked_backup_root(profile, args.backup_root, master_path, *target_roots)
                if args.allowed_signers:
                    res = sync_signed_skills(args, master_path, target_root)
                else:
                    res = sync_skills_from_master(
                        master_skills_dir=master_skills_dir,
                        target_root=target_root,
                        apply=args.apply,
                        force=args.force,
                        skill_names=args.skills,
                        only_existing=not args.all,
                        backup_root=args.backup_root,
                        no_backup=args.no_backup,
                        protected=(master_path, *target_roots),
                    )
                all_results.extend(res)
                if is_shared_profile:
                    planned_replacements = frozenset(
                        item["skill"] for item in res if not args.apply and item["changed"]
                    )
                    all_results.extend(
                        retire_codex_duplicates(shared_root, args.apply, args.skills, planned_replacements)
                    )

        print_sync_results(all_results, args.apply, args.json)
        return 0

    return 2


def print_sync_results(results: list[dict[str, object]], apply: bool, as_json: bool) -> None:
    if as_json:
        print(json.dumps(results, indent=2))
        return
    for item in results:
        print(f"Skill '{item['skill']}' -> {item['target']}:")
        for action in item["actions"]:
            prefix = ""
            if not apply and not action.startswith(("target already", "skill '", "kept ")):
                prefix = "would "
            print(f"  {prefix}{action}")


if __name__ == "__main__":
    raise SystemExit(main())
