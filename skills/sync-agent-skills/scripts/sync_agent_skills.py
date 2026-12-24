#!/usr/bin/env python3
"""Inventory and conservative copy helper for profile-level agent skills."""

from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
import os
import queue
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import tomllib
import zipfile
from contextlib import contextmanager, nullcontext
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import TYPE_CHECKING, Iterable
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from signed_skills import SignedFile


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


def paths_identical(source: Path, target: Path) -> bool:
    """Compare contents, ignoring build caches that sync never copies."""
    if source.is_file() and target.is_file():
        return sha256_file(source) == sha256_file(target)
    if source.is_dir() and target.is_dir():
        comparison = filecmp.dircmp(source, target)
        if comparison.funny_files:
            return False
        if not all(is_build_cache(source / name) for name in comparison.left_only):
            return False
        if not all(is_build_cache(target / name) for name in comparison.right_only):
            return False
        # filecmp.dircmp only compares os.stat() signatures by default.
        # Check actual contents for differing files or subdirectories:
        for common_file in comparison.common_files:
            if sha256_file(source / common_file) != sha256_file(target / common_file):
                return False
        return all(
            is_build_cache(source / child) and is_build_cache(target / child)
            or paths_identical(source / child, target / child)
            for child in comparison.common_dirs
        )
    return False


def backup_path(target: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup_dir = target.parent / ".sync-agent-skills-backups"
    return backup_dir / f"{target.name}.{stamp}"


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
def profile_write_lock(profile_root: Path):
    profile_root = profile_root.resolve()
    lock_path = profile_root.parent / ".sync-agent-skills.lock"
    reject_signed_ancestors(lock_path.parent)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as lock:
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
) -> list[dict[str, object]]:
    """Update skills in target_root from master_skills_dir."""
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
    import signed_skills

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
    import signed_skills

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
                default_backup_root = target_root / ".sync-agent-skills-backups"
                backup_root = args.backup_root or default_backup_root
                backup_root = backup_root.expanduser().resolve()
                if (backup_root.is_relative_to(target_root) and backup_root != default_backup_root
                        or backup_root.is_relative_to(args.master.expanduser().resolve())):
                    raise ValueError("Use the default hidden backup directory or a backup root outside the profile and master")
                backup = backup_root / backup_path(target).name
                actions.insert(0, f"backup {target} to {backup}")
            actions.insert(0, f"install verified files in {target}")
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
    import signed_skills

    if os.name == "nt":
        from windows_streams import stream_digests

    def metadata(path: Path) -> tuple[int, StreamDigests]:
        return stat.S_IMODE(path.stat().st_mode), stream_digests(path) if os.name == "nt" else ()

    files, directories = signed_skills.regular_tree(root)
    return {
        name: (signed_skills.file_digest(path), *metadata(path))
        for name, path in files.items()
    }, {name: metadata(root / name) for name in sorted(directories | {""})}


def copy_signed_tree(source: Path, target: Path) -> None:
    if os.name != "nt":
        shutil.copytree(source, target, symlinks=True)
        return

    from windows_streams import copy_directory_streams

    shutil.copytree(source, target, symlinks=True)
    copy_directory_streams(source, target)


def publish_signed_skill(
    staged: Path, target: Path, baseline: SkillTreeSignature | None, backup: Path | None,
    staged_signature: SkillTreeSignature | None = None,
) -> None:
    if staged_signature is None:
        staged_signature = skill_tree_signature(staged)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Keep displaced files outside discovery, on the target filesystem for rollback.
    transaction = Path(tempfile.mkdtemp(prefix=".signed-skill-", dir=target.parent))
    incoming = transaction / "incoming"
    displaced = transaction / "previous"
    installed = False
    try:
        copy_signed_tree(staged, incoming)
        if skill_tree_signature(incoming) != staged_signature:
            raise ValueError(f"Could not copy all staged skill data: {target}")
        if backup is not None:
            backup.parent.mkdir(parents=True, exist_ok=True)
        if baseline is not None:
            target.rename(displaced)
            if skill_tree_signature(displaced) != baseline:
                raise ValueError(f"Profile skill changed during staging: {target}")
        elif os.path.lexists(target):
            raise ValueError(f"Profile skill appeared during staging: {target}")
        if backup is not None:
            # Finish the requested backup while the previous folder can still be restored.
            with tempfile.TemporaryDirectory(prefix=".signed-skill-backup-", dir=backup.parent) as temporary:
                staged_backup = Path(temporary) / "previous"
                copy_signed_tree(displaced, staged_backup)
                if skill_tree_signature(staged_backup) != baseline:
                    raise ValueError(f"Could not back up all skill data: {target}")
                staged_backup.rename(backup)
            if skill_tree_signature(displaced) != baseline:
                raise ValueError(f"Profile skill changed during backup: {target}")
        incoming.rename(target)
        installed = True
    finally:
        if displaced.exists() and not installed:
            try:
                displaced.rename(target)
            except OSError as error:
                raise RuntimeError(f"Restore the previous skill from {displaced}") from error
        shutil.rmtree(transaction, onerror=retry_read_only_cleanup)


def retry_read_only_cleanup(function, path, error):
    if isinstance(error[1], PermissionError):
        os.chmod(path, stat.S_IWRITE)
        function(path)
    else:
        raise error[1]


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


def reject_signed_ancestors(path: Path) -> None:
    for parent in (path, *path.parents):
        if parent.is_dir() and any(is_receipt_name(child.name) for child in parent.iterdir()):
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
    directory: str, names: list[str], omit_root: Path | None = None,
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
        if is_build_cache(child):
            omitted.append(name)
    return omitted


def copy_source(source: Path, target_root: Path, target_name: str | None, apply: bool, force: bool,
                backup_root: Path | None = None, no_backup: bool = False, *,
                strip_install_receipt: bool = False) -> dict[str, object]:
    name = target_name if target_name is not None else source.name
    if (not name or name in {".", ".."} or name != name.rstrip(" .")
            or any(character in name for character in '/\\:<>"|?*')
            or any(ord(character) < 32 for character in name) or is_reserved_windows_name(name)):
        raise ValueError("target name must be a single non-reserved filename")
    if is_receipt_name(name) or is_receipt_name(source.name):
        raise ValueError("Installed signature receipts cannot be copied by unsigned sync")
    source = source.expanduser().resolve()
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
    if receipt := find_receipt(resolved_target):
        raise ValueError(f"{receipt.parent} requires signed sync with --allowed-signers")
    if strip_install_receipt:
        if not source.is_dir() or not (source / "SKILL.md").is_file():
            raise ValueError("--strip-install-receipt requires a skill directory")
        if backup_root is not None and backup_root.expanduser().resolve().is_relative_to(source):
            raise ValueError("Backup root must be outside source and target")
        for child in source.iterdir():
            if not is_receipt_name(child.name) and (receipt := find_receipt(child)):
                raise ValueError(f"Installed signature receipts cannot be copied by unsigned sync: {receipt}")
        with tempfile.TemporaryDirectory(prefix="export-skill-") as temporary:
            exported = Path(temporary) / name

            def omit_receipt(directory: str, names: list[str]) -> list[str]:
                return names_to_omit(directory, names, omit_root=source)

            shutil.copytree(source, exported, ignore=omit_receipt)
            result = copy_unsigned_content(exported, target_root, target, apply, force, backup_root, no_backup)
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
            result = copy_source(resolved, target_root, name, apply, force, backup_root, no_backup)
            result["source"] = str(source)
            result["external_source"] = provenance
            result["actions"].insert(0, f"resolved {provenance['repository']} at {provenance['revision']}")
        return result
    return copy_unsigned_content(source, target_root, target, apply, force, backup_root, no_backup)


def copy_unsigned_content(
    source: Path, target_root: Path, target: Path, apply: bool, force: bool,
    backup_root: Path | None, no_backup: bool,
) -> dict[str, object]:
    resolved_target = target.resolve()
    if receipt := find_receipt(source):
        raise ValueError(f"Installed signature receipts cannot be copied by unsigned sync: {receipt}")
    result = {
        "source": str(source), "target": str(target), "apply": apply, "changed": False, "actions": [],
    }
    if no_backup and backup_root is not None:
        raise ValueError("--no-backup and --backup-root cannot be combined")
    if not no_backup:
        backup_root = (backup_root.expanduser().absolute() if backup_root is not None
                       else target.parent / ".sync-agent-skills-backups")
        resolved_backup = backup_root.resolve()
        reject_signed_ancestors(resolved_backup)
        if resolved_backup.is_relative_to(resolved_target) or resolved_backup.is_relative_to(source):
            raise ValueError("Backup root must be outside source and target")
    if not target_root.exists():
        result["actions"].append(f"create directory {target_root}")
        if apply:
            target_root.mkdir(parents=True, exist_ok=True)
    if target.exists() and paths_identical(source, target):
        result["actions"].append("target already matches source")
        return result
    backup = None
    if target.exists():
        if not force:
            result["actions"].append("target differs; rerun with --force to replace")
            return result
        if no_backup:
            result["actions"].append(f"replace {target} without a retained backup")
        else:
            backup = backup_root / backup_path(target).name
            result["actions"].append(f"backup {target} to {backup}")
    result["actions"].append(f"copy {source} to {target}")
    result["changed"] = True
    if apply:
        with tempfile.TemporaryDirectory(prefix=".unsigned-skill-", dir=target_root) as temporary:
            staging = Path(temporary)
            incoming = staging / "incoming"
            if source.is_dir():
                shutil.copytree(source, incoming, ignore=names_to_omit)
            else:
                shutil.copy2(source, incoming)
            if receipt := find_receipt(incoming):
                raise ValueError(f"Installed signature receipts cannot be copied by unsigned sync: {receipt}")
            if receipt := find_receipt(target):
                raise ValueError(f"{receipt.parent} requires signed sync with --allowed-signers")
            displaced = None
            if target.exists():
                displaced = (staging / "previous") if no_backup else backup
                displaced.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(target), str(displaced))
            try:
                incoming.rename(target)
            except BaseException:
                if displaced is not None:
                    shutil.move(str(displaced), str(target))
                raise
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


def write_json_object(path: Path, data: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup = backup_path(path)
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backup)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, indent=4)
        handle.write("\n")


def doctor_vscode(settings_path: Path | None, apply: bool) -> dict[str, object]:
    settings_path = (settings_path or vscode_user_settings_path()).expanduser()
    settings_exists = settings_path.exists()
    settings, settings_is_jsonc = load_json_object(settings_path)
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
        if settings_exists:
            actions.append(f"backup existing settings beside {settings_path}")
        if settings_is_jsonc:
            actions.append("preserve JSONC comments and trailing commas with a manual or JSONC-aware edit")
        if apply:
            if settings_is_jsonc:
                raise ValueError(
                    f"refusing to rewrite JSONC settings as strict JSON: {settings_path}; "
                    "apply the reported settings with a JSONC-aware editor"
                )
            write_json_object(settings_path, desired)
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
    sync_parser.add_argument("--no-backup", action="store_true", help="Replace without retaining a backup")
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
    sync_from_master_parser.add_argument("--no-backup", action="store_true", help="Replace without retaining a backup")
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
        import signed_skills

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

        target_roots = [target.expanduser().resolve() for target in args.target_root]
        all_results = []
        for target_root in target_roots:
            is_shared_profile = target_root == shared_root.resolve()
            with profile_write_lock(target_root) if args.apply else nullcontext():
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
