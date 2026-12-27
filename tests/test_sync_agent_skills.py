from __future__ import annotations

import errno
import importlib.util
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from unittest.mock import patch


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = REPOSITORY_ROOT / "skills" / "sync-agent-skills" / "scripts" / "sync_agent_skills.py"
SPEC = importlib.util.spec_from_file_location("sync_agent_skills", MODULE_PATH)
assert SPEC and SPEC.loader
sync_agent_skills = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync_agent_skills)


def load_sync_helper(name: str):
    spec = importlib.util.spec_from_file_location(name, MODULE_PATH.with_name(f"{name}.py"))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def setUpModule():
    helpers = {"signed_skills": load_sync_helper("signed_skills")}
    if os.name == "nt":
        helpers["windows_streams"] = load_sync_helper("windows_streams")
    unittest.enterModuleContext(patch.dict(sys.modules, helpers))
    unittest.enterModuleContext(fixture_rollback_trash())
    unittest.enterModuleContext(patch.object(sync_agent_skills, "recycle_backup",
                                             side_effect=AssertionError("unexpected recycling")))


@contextmanager
def fixture_rollback_trash():
    with tempfile.TemporaryDirectory() as directory:
        def recycle(path):
            if not path.name.startswith(".sync-rollback-") or not path.resolve().is_relative_to(Path(directory).parent.resolve()):
                raise AssertionError(f"Unexpected rollback recycle request: {path}")
            return path.rename(Path(directory) / path.name)

        with patch.object(sync_agent_skills, "recycle_directory", recycle):
            yield


def fixture_cli_command(*args):
    return [sys.executable, "-B", str(Path(__file__).resolve()), "--fixture-cli", *args]


def fixture_recycle(root: Path):
    def recycle(path: Path):
        if not path.resolve().is_relative_to(root.resolve()):
            raise AssertionError(f"Backup outside fixture: {path}")
        path.rename(root / "recycled")

    return patch.object(sync_agent_skills, "recycle_backup", side_effect=recycle)


def fixture_environment(**variables: str):
    return patch.object(os, "environ", {**os.environ, **variables})


def fixture_git(directory: Path, *args: str) -> None:
    result = subprocess.run(["git", *args], cwd=directory, env=os.environ.copy(), capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(f"git {args} in {directory} exited {result.returncode}\n{result.stdout}{result.stderr}")


@unittest.skipUnless(shutil.which("ssh-keygen"), "OpenSSH is required for signed skill tests")
class SignedSkillTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.master = self.root / "source"
        self.source = self.master / "skills/demo"
        self.source.mkdir(parents=True)
        self.target = self.root / "profile/demo"
        self.key = self.root / "signing_key"
        self.signers = self.root / "allowed_signers"
        self.manifest = self.master / ".skill-signatures.json"
        self.run_command("git", "init", str(self.master))
        self.run_command("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(self.key))
        self.signers.write_text("ai-skills " + self.key.with_suffix(".pub").read_text(), encoding="ascii")
        (self.source / "SKILL.md").write_text("---\nname: demo\ndescription: demo\n---\n", encoding="utf-8")
        for name in ("obsolete.mp4", "edited.mp4"):
            (self.source / name).write_bytes(b"tracked video")
        self.commit_source()
        self.sign_source()

    def run_command(self, *args, expected=0):
        if args[:2] == (sys.executable, str(MODULE_PATH)):
            args = fixture_cli_command(*args[2:])
        result = subprocess.run(args, cwd=self.root, capture_output=True, text=True)
        self.assertEqual(expected, result.returncode, result.stdout + result.stderr)
        return result

    def commit_source(self):
        self.run_command("git", "-C", str(self.master), "add", "skills")
        self.run_command("git", "-C", str(self.master), "-c", "user.name=Test", "-c", "user.email=test@example.test",
                         "-c", "commit.gpgsign=false", "commit", "-m", "fixture")

    def sign_source(self):
        self.manifest.unlink(missing_ok=True)
        self.run_command(sys.executable, str(MODULE_PATH), "sign-skills", "--master", str(self.master),
                         "--signing-key", str(self.key), "--output", str(self.manifest))

    def sync(self, *options, expected=0):
        return self.run_command(
            sys.executable, str(MODULE_PATH), "sync-from-master", "--master", str(self.master),
            "--target-root", str(self.target.parent), "--all", "--force", "--json",
            *options, expected=expected,
        )

    def retire_videos(self):
        (self.source / "obsolete.mp4").unlink()
        (self.source / "edited.mp4").unlink()
        self.commit_source()
        self.sign_source()

    def rotate_signed_backup(self):
        argv = ["sync-agent-skills", "sync-from-master", "--master", str(self.master),
                "--target-root", str(self.target.parent), "--all", "--force", "--apply",
                "--allowed-signers", str(self.signers)]
        with fixture_recycle(self.root), patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
            self.assertEqual(0, sync_agent_skills.main())
        self.assertTrue((self.root / "recycled/previous").is_dir())

    def test_prunes_only_unchanged_previously_signed_files(self):
        # Legacy content is retained on the first signed sync.
        self.target.mkdir(parents=True)
        (self.target / "local.mp4").write_bytes(b"local video")
        (self.source / "untracked.mp4").write_bytes(b"untracked video")
        options = ("--allowed-signers", str(self.signers))
        self.sync(*options, "--apply")
        self.assertTrue((self.target / ".skill-signature.json").is_file())
        self.assertFalse((self.target / "untracked.mp4").exists())
        (self.target / "edited.mp4").write_bytes(b"local edit")

        self.retire_videos()
        preview = json.loads(self.sync(*options).stdout)[0]
        self.assertIn("prune signed file removed from source: obsolete.mp4", preview["actions"])
        self.assertIn("kept changed or read-only file removed from source: edited.mp4", preview["actions"])
        self.assertTrue((self.target / "obsolete.mp4").is_file())
        self.rotate_signed_backup()
        self.assertFalse((self.target / "obsolete.mp4").exists())
        self.assertEqual(b"local video", (self.target / "local.mp4").read_bytes())
        self.assertEqual(b"local edit", (self.target / "edited.mp4").read_bytes())
        backup = sync_agent_skills.backup_path(self.target)
        self.assertTrue((backup / "previous/obsolete.mp4").is_file())
        self.assertTrue((backup / "previous/.skill-signature.json").is_file())
        self.assertFalse(backup.is_relative_to(self.target.parent))
        self.assertFalse(json.loads(self.sync(*options).stdout)[0]["changed"])

    def test_rejects_tampered_or_stale_source_and_unsigned_downgrade(self):
        options = ("--allowed-signers", str(self.signers))
        self.sync(*options, "--apply")
        original = self.manifest.read_bytes()
        changed = json.loads(original)
        changed["demo"]["manifest"]["files"]["SKILL.md"]["sha256"] = "tampered"
        self.manifest.write_text(json.dumps(changed), encoding="utf-8")
        self.assertIn("did not verify", self.sync(*options, "--apply", expected=1).stderr)
        self.manifest.write_bytes(original)
        (self.source / "new.txt").write_text("new tracked file", encoding="utf-8")
        self.commit_source()
        self.assertIn("do not match", self.sync(*options, "--apply", expected=1).stderr)
        self.assertIn("requires signed sync", self.sync("--apply", expected=1).stderr)
        self.assertTrue((self.target / "obsolete.mp4").is_file())
        self.assertFalse((self.target / "new.txt").exists())

    def test_invalid_previous_signature_preserves_obsolete_files(self):
        options = ("--allowed-signers", str(self.signers))
        self.sync(*options, "--apply")
        (self.target / ".skill-signature.json").write_text("{}", encoding="utf-8")
        self.retire_videos()
        result = self.sync(*options, "--apply", "--no-backup")
        self.assertIn("previous skill signature is invalid", result.stdout)
        self.assertTrue((self.target / "obsolete.mp4").is_file())

    def test_preserves_local_pointer_and_repairs_tracked_files_named_tags(self):
        self.target.mkdir(parents=True)
        local_pointer = self.target / "external-source.json"
        local_pointer.write_text("local data", encoding="utf-8")
        (self.source / "tags").write_bytes(b"tracked tags")
        self.commit_source()
        self.sign_source()
        options = ("--allowed-signers", str(self.signers), "--apply")
        self.sync(*options)
        self.assertEqual("local data", local_pointer.read_text(encoding="utf-8"))
        (self.target / "tags").write_bytes(b"edited")
        self.rotate_signed_backup()
        self.assertEqual(b"tracked tags", (self.target / "tags").read_bytes())

    def test_prune_allows_tracked_directory_to_become_a_file(self):
        media = self.source / "media"
        media.mkdir()
        (media / "old.mp4").write_bytes(b"tracked file")
        self.commit_source()
        self.sign_source()
        options = ("--allowed-signers", str(self.signers), "--apply")
        self.sync(*options)
        (media / "old.mp4").unlink()
        media.rmdir()
        media.write_bytes(b"replacement file")
        self.commit_source()
        self.sign_source()
        self.sync(*options)
        self.assertEqual(b"replacement file", (self.target / "media").read_bytes())

    def test_executable_mode_is_authenticated(self):
        self.run_command("git", "-C", str(self.master), "update-index", "--chmod=+x", "skills/demo/SKILL.md")
        self.run_command("git", "-C", str(self.master), "-c", "user.name=Test", "-c", "user.email=test@example.test",
                         "-c", "commit.gpgsign=false", "commit", "-m", "change mode")
        result = self.sync("--allowed-signers", str(self.signers), "--apply", expected=1)
        self.assertIn("do not match", result.stderr)
        self.assertFalse(self.target.exists())

    def test_publish_restores_live_skill_when_it_changed_after_staging(self):
        helpers = {"signed_skills": load_sync_helper("signed_skills")}
        if os.name == "nt":
            helpers["windows_streams"] = load_sync_helper("windows_streams")
        with patch.dict(sys.modules, helpers):
            self.target.mkdir(parents=True)
            video = self.target / "obsolete.mp4"
            video.write_bytes(b"original")
            baseline = sync_agent_skills.skill_tree_signature(self.target)
            staged = self.root / "staged"
            staged.mkdir()
            (staged / "SKILL.md").write_bytes(b"new")
            video.write_bytes(b"edit during sync")
            with self.assertRaisesRegex(ValueError, "changed during staging"):
                sync_agent_skills.publish_signed_skill(staged, self.target, baseline, None)
            self.assertEqual(b"edit during sync", video.read_bytes())

    def test_invalid_backup_destination_leaves_profile_unchanged(self):
        options = ("--allowed-signers", str(self.signers), "--apply")
        self.sync(*options)
        self.retire_videos()
        backup = self.root / "invalid-backup"
        backup.write_bytes(b"existing file")
        self.sync(*options, "--backup-root", str(backup), expected=1)
        self.assertEqual(b"tracked video", (self.target / "obsolete.mp4").read_bytes())
        self.assertFalse(list(self.target.parent.glob(".signed-skill-*")))

    def test_preserves_retired_files_with_local_permission_changes(self):
        options = ("--allowed-signers", str(self.signers), "--apply", "--no-backup")
        self.sync(*options)
        installed = self.target / "obsolete.mp4"
        installed.chmod(stat.S_IREAD if os.name == "nt" else 0o600)
        self.addCleanup(installed.chmod, stat.S_IWRITE | stat.S_IREAD)
        self.retire_videos()
        self.sync(*options)
        self.assertEqual(b"tracked video", installed.read_bytes())

    @unittest.skipUnless(os.name == "nt", "Windows alternate data streams")
    def test_preserves_alternate_streams_on_retired_video_without_backup(self):
        options = ("--allowed-signers", str(self.signers), "--apply", "--no-backup")
        self.sync(*options)
        retired = self.target / "obsolete.mp4"
        stream = Path(f"{retired}:local-notes")
        stream.write_bytes(b"unsynced edit")
        directory_stream = Path(f"{self.target}:profile-notes")
        directory_stream.write_bytes(b"local folder metadata")
        nested = self.target / "media"
        nested.mkdir()
        nested_stream = Path(f"{nested}:local-notes")
        nested_stream.write_bytes(b"read-only folder metadata")
        nested.chmod(stat.S_IREAD)
        self.retire_videos()
        result = json.loads(self.sync(*options).stdout)[0]
        self.assertIn("kept file with Windows alternate data streams: obsolete.mp4", result["actions"])
        self.assertEqual(b"tracked video", retired.read_bytes())
        self.assertEqual(b"unsynced edit", stream.read_bytes())
        self.assertEqual(b"local folder metadata", directory_stream.read_bytes())
        self.assertEqual(b"read-only folder metadata", nested_stream.read_bytes())
        self.assertFalse(nested.stat().st_mode & stat.S_IWRITE)
        self.assertFalse((self.target / "edited.mp4").exists())
        self.assertFalse((self.target.parent / ".sync-agent-skills-backups").exists())

    def test_unsigned_copy_rejects_receipt_in_source(self):
        source = self.root / "unsigned"
        source.mkdir()
        receipt = json.loads(self.manifest.read_bytes())["demo"]
        (source / ".skill-signature.json").write_text(json.dumps(receipt), encoding="utf-8")
        result = self.run_command(
            sys.executable, str(MODULE_PATH), "sync", "--source", str(source),
            "--target-root", str(self.target.parent), "--apply", expected=1,
        )
        self.assertIn("receipts cannot be copied", result.stderr)
        self.assertFalse((self.target.parent / "unsigned").exists())

    def test_unsigned_copy_rejects_standalone_nested_and_renamed_receipts(self):
        self.sync("--allowed-signers", str(self.signers), "--apply")
        receipt = self.target / ".skill-signature.json"
        innocent = self.root / "receipt.txt"
        shutil.copy2(receipt, innocent)
        target_root = self.root / "unsigned"
        for source, target_name in (
            (receipt, "ordinary.json"),
            (self.target.parent, "nested"),
            (innocent, ".SKILL-SIGNATURE.JSON"),
        ):
            with self.subTest(source=source, target_name=target_name):
                result = self.run_command(
                    sys.executable, str(MODULE_PATH), "sync", "--source", str(source),
                    "--target-root", str(target_root), "--target-name", target_name,
                    "--apply", expected=1,
                )
                self.assertIn("receipts cannot be copied", result.stderr)
                self.assertFalse(target_root.exists())
        result = self.run_command(
            sys.executable, str(MODULE_PATH), "sync", "--source", str(self.source.parent),
            "--target-root", str(self.root), "--target-name", self.target.parent.name,
            "--force", "--apply", expected=1,
        )
        self.assertIn("requires signed sync", result.stderr)
        self.assertTrue(receipt.exists())

    def test_exports_signed_install_for_publication_without_copying_receipt(self):
        self.sync("--allowed-signers", str(self.signers), "--apply")
        receipt = self.target / ".skill-signature.json"
        original = receipt.read_bytes()
        (self.target / "SKILL.md").write_text("local edit", encoding="utf-8")
        (self.target / "external-source.json").write_text("local data", encoding="utf-8")
        command = (
            sys.executable, str(MODULE_PATH), "sync", "--source", str(self.target),
            "--target-root", str(self.source.parent), "--strip-install-receipt", "--force", "--no-backup",
        )
        self.run_command(*command)
        self.assertNotEqual("local edit", (self.source / "SKILL.md").read_text(encoding="utf-8"))
        self.run_command(*command, "--apply")
        self.assertEqual("local edit", (self.source / "SKILL.md").read_text(encoding="utf-8"))
        self.assertEqual("local data", (self.source / "external-source.json").read_text(encoding="utf-8"))
        self.assertFalse((self.source / receipt.name).exists())
        self.assertEqual(original, receipt.read_bytes())

    def test_rejects_git_export_omissions_before_pruning(self):
        options = ("--allowed-signers", str(self.signers), "--apply")
        self.sync(*options)
        (self.source / ".gitattributes").write_text("*.mp4 export-ignore\n", encoding="ascii")
        self.commit_source()
        result = self.sync(*options, expected=1)
        self.assertIn("Git archive omitted tracked skill file", result.stderr)
        self.assertTrue((self.target / "obsolete.mp4").is_file())

    def test_signed_install_and_export_keep_managed_obj_files(self):
        write_dotnet_project(self.source / "tools")
        tracked = "tools/obj/Debug/net8.0/Tool.AssemblyInfo.cs"
        self.run_command("git", "-C", str(self.master), "add", "-f", "skills/demo/tools/obj")
        self.commit_source()
        self.sign_source()
        options = ("--allowed-signers", str(self.signers), "--apply", "--no-backup")
        self.sync(*options)
        (self.target / tracked).write_bytes(b"edit")
        self.sync(*options)
        self.assertEqual(b"generated", (self.target / tracked).read_bytes())
        noise = "tools/obj/Debug/net8.0/Tool.assets.cache"
        (self.target / noise).write_bytes(b"local build")
        exported = self.root / "export/demo"
        sync_agent_skills.copy_source(self.target, exported.parent, None, True, True, strip_install_receipt=True)
        self.assertEqual(b"generated", (exported / tracked).read_bytes())
        self.assertFalse((exported / noise).exists())
        self.assertFalse((exported / ".skill-signature.json").exists())


def write_build_cache(directory: Path, output: str = "output") -> None:
    directory.mkdir(parents=True)
    (directory / "CACHEDIR.TAG").write_bytes(sync_agent_skills.CACHE_DIRECTORY_SIGNATURE + b"\n")
    (directory / "output.bin").write_text(output, encoding="utf-8")


def write_dotnet_project(project: Path) -> Path:
    obj = project / "obj"
    framework = obj / "Debug/net8.0"
    (framework / "refint").mkdir(parents=True)
    (project / "Tool.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk"/>', encoding="utf-8")
    (obj / "project.assets.json").write_text('{"version": 3}', encoding="utf-8")
    (obj / "Tool.csproj.nuget.g.props").write_text("<Project/>", encoding="utf-8")
    (obj / "project.nuget.cache").write_text("{}", encoding="utf-8")
    (framework / "Tool.AssemblyInfo.cs").write_text("generated", encoding="utf-8")
    (framework / "refint/Tool.dll").write_bytes(b"assembly")
    return obj


class BackupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "source/demo"
        self.target = self.root / "profile/demo"
        for folder, text in ((self.target, "original"), (self.source, "first")):
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(text, encoding="utf-8")
        self.backup = sync_agent_skills.backup_path(self.target)

    def replace(self, apply=True, root=None):
        return sync_agent_skills.copy_source(self.source, self.target.parent, None, apply, True, root)

    @unittest.skipUnless(os.name == "nt", "Windows installed recycler binding")
    def test_self_update_uses_running_recycler_before_and_after_publication(self):
        name = "sync-agent-skills"
        source = self.root / "master/skills" / name
        target = self.root / "installed/skills" / name
        for skill in (source, target):
            scripts = skill / "scripts"
            scripts.mkdir(parents=True)
            for filename in (MODULE_PATH.name, "signed_skills.py", "windows_streams.py"):
                shutil.copy2(MODULE_PATH.with_name(filename), scripts / filename)

        def version(skill, number):
            (skill / "SKILL.md").write_text(str(number), encoding="utf-8")
            (skill / "scripts/windows_recycle.py").write_text(
                "from pathlib import Path\n"
                "def recycle(path):\n"
                "    root = Path.cwd()\n"
                "    assert path.resolve().is_relative_to(root)\n"
                "    with (root / 'events').open('a') as events:\n"
                f"        events.write('{number}\\n')\n"
                "    return path.rename(root / ('recycled-' + path.name))\n",
                encoding="utf-8",
            )

        version(target, 1)
        for number in (2, 3):
            version(source, number)
            result = subprocess.run(
                [sys.executable, "-B", str(target / "scripts" / MODULE_PATH.name),
                 "sync-from-master", "--master", str(source.parent.parent),
                 "--target-root", str(target.parent), "--skill", name, "--force", "--apply"],
                cwd=self.root, capture_output=True, text=True,
            )
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            self.assertEqual(str(number), (target / "SKILL.md").read_text())
        self.assertEqual(["1", "2", "2"], (self.root / "events").read_text().splitlines())
        self.assertEqual("2", (sync_agent_skills.backup_path(target) / "previous/SKILL.md").read_text())

    def test_rotation_follows_target_across_default_and_explicit_roots(self):
        first, second = self.root / "first", self.root / "second"
        slots = [sync_agent_skills.backup_path(self.target, root) for root in (None, first, second)]
        registry = self.root / ".sync-agent-skills-locations"
        self.replace()
        self.assertFalse(registry.exists())
        previous = self.backup
        for number, root in enumerate((first, second, None, first, first), 1):
            installed = (self.target / "SKILL.md").read_bytes()
            (self.source / "SKILL.md").write_text(str(number), encoding="utf-8")
            destination = sync_agent_skills.backup_path(self.target, root)
            with self.subTest(number=number), fixture_recycle(self.root) as recycle:
                preview = self.replace(False, root)
                recycle.assert_not_called()
                self.assertIn(f"recycle previous backup {previous}", preview["actions"])
                if number == 1:
                    self.assertFalse(registry.exists())
                self.assertEqual(preview["actions"], self.replace(root=root)["actions"])
                self.assertFalse(self.replace(root=root)["changed"])
                recycle.assert_called_once_with(previous)
            self.assertEqual([destination], [path for path in slots if path.exists()])
            self.assertEqual(installed, (destination / "previous/SKILL.md").read_bytes())
            (self.root / "recycled").rename(self.root / f"recycled-{number}")
            previous = destination
        self.assertEqual(2, len(list(registry.rglob("*.json"))))

    def test_rejects_unverified_old_backup_and_damaged_location_record_during_root_change(self):
        first = self.root / "first"
        self.replace(root=first)
        (self.source / "SKILL.md").write_bytes(b"second")
        previous = sync_agent_skills.backup_path(self.target, first) / "previous/SKILL.md"
        previous.write_bytes(b"local edit")
        with self.assertRaisesRegex(ValueError, "modified backup"):
            self.replace()
        self.assertEqual(b"local edit", previous.read_bytes())
        previous.write_bytes(b"original")
        record, = (self.root / ".sync-agent-skills-locations").rglob("*.json")
        record.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Invalid backup location"):
            self.replace(root=self.root / "second")
        self.assertEqual(b"first", (self.target / "SKILL.md").read_bytes())
        self.assertEqual(b"original", previous.read_bytes())
        self.assertFalse(self.backup.exists())
        self.assertEqual(b"{}", record.read_bytes())

    def test_location_records_reject_redirected_or_protected_destinations(self):
        registry = self.root / ".sync-agent-skills-locations"
        with self.assertRaisesRegex(ValueError, "overlap"):
            self.replace(root=registry / "explicit")
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(self.source), str(registry))
        else:
            registry.symlink_to(self.source, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "redirected"):
            self.replace(root=self.root / "explicit")
        self.assertEqual(["SKILL.md"], [path.name for path in self.source.iterdir()])
        self.assertEqual(b"original", (self.target / "SKILL.md").read_bytes())

    def test_location_record_alone_cannot_authorize_recycling(self):
        root = self.root / "unrelated"
        plan = sync_agent_skills.inspect_backup_locations(self.target, root, ())
        entry, record = plan.registration
        entry.parent.mkdir(parents=True)
        entry.write_bytes(record)
        plan.destination.mkdir(parents=True)
        notes = plan.destination / "notes"
        notes.write_bytes(b"unknown data")
        with self.assertRaisesRegex(ValueError, "Unrecognized backup"):
            self.replace()
        self.assertEqual(b"unknown data", notes.read_bytes())
        self.assertEqual(b"original", (self.target / "SKILL.md").read_bytes())
        self.assertFalse(self.backup.exists())

    @unittest.skipUnless(os.name == "nt", "Windows Shell progress callbacks")
    def test_windows_sink_vetoes_permanent_deletion_and_requires_recycle_evidence(self):
        windows = load_sync_helper("windows_recycle")
        sink = windows.RecycleSink()
        self.assertEqual(windows.E_ABORT, sink.before_delete(None, 0, None))
        self.assertFalse(sink.approved)
        flags = windows.TSF_DELETE_RECYCLE_IF_POSSIBLE
        self.assertEqual(0, sink.before_delete(None, flags, None))
        self.assertEqual(windows.E_ABORT, sink.after_delete(None, flags, None, 0, None))
        self.assertIsInstance(sink.error, OSError)
        self.assertIsNone(sink.recycled)

    def test_signed_publication_restores_edit_made_at_backup_publication(self):
        move = sync_agent_skills.rename_noreplace

        def edit_displaced(source, destination):
            move(source, destination)
            if destination == self.backup:
                previous, = self.target.parent.glob(".sync-rollback-*/previous/SKILL.md")
                previous.write_bytes(b"concurrent edit")

        baseline = sync_agent_skills.skill_tree_signature(self.target)
        with patch.object(sync_agent_skills, "rename_noreplace", edit_displaced):
            with self.assertRaisesRegex(ValueError, "changed during backup"):
                sync_agent_skills.publish_signed_skill(self.source, self.target, baseline, self.backup)
        self.assertEqual(b"concurrent edit", (self.target / "SKILL.md").read_bytes())
        self.assertEqual(b"original", (self.backup / "previous/SKILL.md").read_bytes())
        self.assertFalse(list(self.target.parent.glob(".sync-rollback-*")))

    def test_published_backup_must_match_owner_and_original_before_installation_and_cleanup(self):
        move = sync_agent_skills.rename_noreplace
        for phase in ("backup", "install"):
            for damage in ("contents", "owner", "resealed"):
                target = self.root / f"{phase}-{damage}/demo"
                shutil.copytree(self.target, target)
                backup = sync_agent_skills.backup_path(target)
                previous = backup / "previous"
                marker = backup / "owner.json"

                def damage_backup(source, destination):
                    move(source, destination)
                    if destination != (backup if phase == "backup" else target):
                        return
                    if damage == "owner":
                        marker.write_bytes(b"unrelated owner")
                    else:
                        (previous / "SKILL.md").write_bytes(b"changed backup")
                        if damage == "resealed":
                            modified = sync_agent_skills.content_signature(previous)
                            marker.write_bytes(sync_agent_skills.backup_record(target, backup, modified))

                with self.subTest(phase=phase, damage=damage), patch.object(sync_agent_skills, "rename_noreplace", damage_backup):
                    expected = ValueError if phase == "backup" else RuntimeError
                    with self.assertRaisesRegex(expected, "modified backup") as failure:
                        sync_agent_skills.copy_source(self.source, target.parent, None, True, True)
                    self.assertIn(str(backup), str(failure.exception))
                    if phase == "backup":
                        self.assertEqual(b"original", (target / "SKILL.md").read_bytes())
                        self.assertFalse(list(target.parent.glob(".sync-rollback-*")))
                    else:
                        rollback, = target.parent.glob(".sync-rollback-*/previous")
                        self.assertIn(str(rollback), str(failure.exception))
                        self.assertEqual(b"original", (rollback / "SKILL.md").read_bytes())
                        self.assertEqual(b"first", (target / "SKILL.md").read_bytes())
                    if damage == "owner":
                        self.assertEqual(b"unrelated owner", marker.read_bytes())
                    else:
                        self.assertEqual(b"changed backup", (previous / "SKILL.md").read_bytes())

    def test_publication_preserves_concurrent_edits_in_rollback_with_and_without_backup(self):
        move = sync_agent_skills.rename_noreplace
        for no_backup in (False, True):
            target = self.root / f"installed-{no_backup}/demo"
            shutil.copytree(self.target, target)

            def edit_displaced(source, destination):
                move(source, destination)
                if destination == target:
                    previous, = target.parent.glob(".sync-rollback-*/previous/SKILL.md")
                    previous.write_bytes(b"concurrent edit")

            with self.subTest(no_backup=no_backup), patch.object(sync_agent_skills, "rename_noreplace", edit_displaced):
                with self.assertRaisesRegex(RuntimeError, "stopped rollback cleanup") as failure:
                    sync_agent_skills.copy_source(self.source, target.parent, None, True, True, no_backup=no_backup)
                previous, = target.parent.glob(".sync-rollback-*/previous")
                self.assertIn(str(previous), str(failure.exception))
                self.assertEqual(b"concurrent edit", (previous / "SKILL.md").read_bytes())
                self.assertEqual(b"first", (target / "SKILL.md").read_bytes())
                self.assertEqual(not no_backup, sync_agent_skills.backup_path(target).exists())

    def test_cleanup_keeps_last_instant_edits_and_new_entries_recoverable(self):
        recycle = sync_agent_skills.recycle_directory
        for no_backup in (False, True):
            for name in ("late-notes", "SKILL.md"):
                target = self.root / f"cleanup-{no_backup}-{name}/demo"
                shutil.copytree(self.target, target)
                recovered = []

                def edit_at_disposal(transaction):
                    (transaction / "previous" / name).write_bytes(b"concurrent edit")
                    recycled = recycle(transaction)
                    recovered.append(recycled / "previous")
                    return recycled

                with (
                    self.subTest(no_backup=no_backup, name=name),
                    patch.object(sync_agent_skills, "recycle_directory", edit_at_disposal),
                    self.assertRaisesRegex(RuntimeError, "stopped rollback cleanup") as failure,
                ):
                    sync_agent_skills.copy_source(self.source, target.parent, None, True, True, no_backup=no_backup)
                previous, = recovered
                self.assertIn(str(previous), str(failure.exception))
                self.assertEqual(b"concurrent edit", (previous / name).read_bytes())
                self.assertEqual(b"first", (target / "SKILL.md").read_bytes())

    def test_unavailable_rollback_recycling_retains_original_and_reports_path(self):
        for no_backup in (False, True):
            target = self.root / f"unavailable-{no_backup}/demo"
            shutil.copytree(self.target, target)
            with (
                self.subTest(no_backup=no_backup),
                patch.object(sync_agent_skills, "recycle_directory", side_effect=OSError("no trash")),
                self.assertRaisesRegex(RuntimeError, "no trash") as failure,
            ):
                sync_agent_skills.copy_source(self.source, target.parent, None, True, True, no_backup=no_backup)
            previous, = target.parent.glob(".sync-rollback-*/previous")
            self.assertIn(str(previous), str(failure.exception))
            self.assertEqual(b"original", (previous / "SKILL.md").read_bytes())
            self.assertEqual(b"first", (target / "SKILL.md").read_bytes())

    def test_rotation_is_per_target_and_preserves_legacy_and_rollback_data(self):
        root = self.root / "backups"
        other = self.root / "second/demo"
        other.mkdir(parents=True)
        (other / "SKILL.md").write_bytes(b"other")
        for folder in (root / "demo.20250101-010203-000000", root / ".pending-interrupted",
                       self.target.parent / ".sync-rollback-interrupted/previous",
                       self.target.parent / ".sync-agent-skills-backups/demo.legacy"):
            folder.mkdir(parents=True)
            (folder / "notes").write_bytes(b"preserve")
        sync_agent_skills.copy_source(self.source, other.parent, None, True, True, root)
        self.replace(root=root)
        (self.source / "SKILL.md").write_bytes(b"second")
        backup = sync_agent_skills.backup_path(self.target, root)
        other_backup = sync_agent_skills.backup_path(other, root)
        with fixture_recycle(self.root) as recycle:
            preview = self.replace(False, root)
            self.assertIn(f"recycle previous backup {backup}", preview["actions"])
            recycle.assert_not_called()
            self.replace(root=root)
            self.assertFalse(self.replace(root=root)["changed"])
            recycle.assert_called_once_with(backup)
        self.assertEqual(b"other", (other_backup / "previous/SKILL.md").read_bytes())
        self.assertEqual(b"first", (backup / "previous/SKILL.md").read_bytes())
        self.assertEqual(b"original", (self.root / "recycled/previous/SKILL.md").read_bytes())
        self.assertEqual([b"preserve"] * 4, [p.read_bytes() for p in self.root.rglob("notes")])

    def test_unknown_slot_and_modified_contents_block_rotation(self):
        self.backup.mkdir(parents=True)
        (self.backup / "notes").write_bytes(b"preserve")
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            self.replace()
        self.backup.rename(self.root / "unknown")
        self.replace()
        (self.source / "SKILL.md").write_bytes(b"second")
        (self.backup / "previous/SKILL.md").write_bytes(b"local edit")
        with self.assertRaisesRegex(ValueError, "modified"):
            self.replace()
        self.assertEqual(b"local edit", (self.backup / "previous/SKILL.md").read_bytes())
        self.assertEqual(b"first", (self.target / "SKILL.md").read_bytes())
        (self.backup / "previous/SKILL.md").write_bytes(b"original")
        (self.backup / "owner.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            self.replace()

    def test_unavailable_recycling_preserves_live_and_prior_data(self):
        self.replace()
        (self.source / "SKILL.md").write_bytes(b"second")
        with patch.object(sync_agent_skills, "recycle_backup", side_effect=OSError("trash unavailable")):
            with self.assertRaisesRegex(OSError, "trash unavailable"):
                self.replace()
        self.assertEqual(b"original", (self.backup / "previous/SKILL.md").read_bytes())
        self.assertEqual(b"first", (self.target / "SKILL.md").read_bytes())
        self.assertEqual([self.target], list(self.target.parent.iterdir()))

    def test_install_failure_restores_target_and_keeps_backup(self):
        rename = sync_agent_skills.rename_noreplace

        def interrupt(path, target):
            if path.name == "incoming":
                raise OSError("install failed")
            return rename(path, target)

        with patch.object(sync_agent_skills, "rename_noreplace", interrupt), self.assertRaisesRegex(OSError, "install failed"):
            self.replace()
        self.assertEqual(b"original", (self.target / "SKILL.md").read_bytes())
        self.assertEqual(b"original", (self.backup / "previous/SKILL.md").read_bytes())

    def test_publication_preserves_file_or_empty_directory_created_at_rename(self):
        rename = sync_agent_skills.rename_noreplace

        def compete(source, destination):
            if source.name == "incoming":
                if source.is_dir():
                    destination.mkdir()
                else:
                    destination.write_bytes(b"competing file")
            rename(source, destination)

        with patch.object(sync_agent_skills, "rename_noreplace", compete):
            for source in (self.source, self.source / "SKILL.md"):
                target = self.target.parent / f"new-{source.name}"
                with self.subTest(source=source), self.assertRaises(OSError):
                    sync_agent_skills.copy_source(source, target.parent, target.name, True, False)
                if source.is_dir():
                    self.assertEqual([], list(target.iterdir()))
                else:
                    self.assertEqual(b"competing file", target.read_bytes())
            settings = self.root / "user/settings.json"
            with self.assertRaises(OSError):
                sync_agent_skills.doctor_vscode(settings, apply=True)
            self.assertEqual(b"competing file", settings.read_bytes())

    def test_restore_preserves_competing_file_and_reports_original_rollback_path(self):
        rename = sync_agent_skills.rename_noreplace
        target = self.target.parent / "notes"
        target.write_bytes(b"original file")

        def compete(source, destination):
            if source.name == "incoming":
                raise OSError("install failed")
            if source.name == "previous" and destination == target:
                destination.write_bytes(b"competing file")
            rename(source, destination)

        with patch.object(sync_agent_skills, "rename_noreplace", compete):
            with self.assertRaisesRegex(RuntimeError, "Restore the previous target") as failure:
                sync_agent_skills.copy_source(self.source / "SKILL.md", target.parent, target.name,
                                              True, True, no_backup=True)
        self.assertEqual(b"competing file", target.read_bytes())
        previous, = target.parent.glob(".sync-rollback-*/previous")
        self.assertIn(str(previous), str(failure.exception))
        self.assertEqual(b"original file", previous.read_bytes())

    def test_backup_publication_preserves_competing_empty_directory_and_restores_target(self):
        rename = sync_agent_skills.rename_noreplace

        def compete(source, destination):
            if destination == self.backup:
                destination.mkdir()
            rename(source, destination)

        with patch.object(sync_agent_skills, "rename_noreplace", compete), self.assertRaises(OSError):
            self.replace()
        self.assertEqual([], list(self.backup.iterdir()))
        self.assertEqual(b"original", (self.target / "SKILL.md").read_bytes())

    def test_posix_rename_requires_exclusive_native_operation(self):
        source, target = self.source / "SKILL.md", self.target / "SKILL.md"
        for platform, symbol, args in (
            ("linux", "renameat2", (-100, os.fsencode(source), -100, os.fsencode(target), 1)),
            ("darwin", "renamex_np", (os.fsencode(source), os.fsencode(target), 4)),
        ):
            with (
                self.subTest(platform=platform),
                patch.object(sys, "platform", platform),
                patch.object(sync_agent_skills.ctypes, "CDLL") as library,
                patch.object(sync_agent_skills.ctypes, "get_errno", return_value=errno.EEXIST),
                patch.object(Path, "rename", side_effect=AssertionError("unsafe fallback")),
            ):
                move = getattr(library.return_value, symbol)
                move.return_value = -1
                with self.assertRaises(FileExistsError):
                    sync_agent_skills.rename_noreplace(source, target)
                move.assert_called_once_with(*args)
                library.return_value = object()
                with self.assertRaisesRegex(OSError, "unavailable"):
                    sync_agent_skills.rename_noreplace(source, target)
        self.assertEqual(b"first", source.read_bytes())
        self.assertEqual(b"original", target.read_bytes())

    def test_unsigned_install_rejects_target_created_after_initial_check(self):
        for force in (False, True):
            target = self.target.parent / f"late-{force}"

            def create_target(*args):
                target.mkdir()
                (target / "notes").write_bytes(b"keep")
                return set()

            with self.subTest(force=force), patch.object(sync_agent_skills, "dotnet_omissions", side_effect=create_target):
                with self.assertRaisesRegex(ValueError, "appeared"):
                    sync_agent_skills.copy_source(self.source, target.parent, target.name, True, force)
            self.assertEqual(b"keep", (target / "notes").read_bytes())
            self.assertFalse(sync_agent_skills.backup_path(target).exists())

    def test_unsigned_install_rejects_late_broken_link(self):
        target = self.target.parent / "late-link"
        destination = self.root / "destination"
        destination.mkdir()

        def create_broken_link(*args):
            if os.name == "nt":
                import _winapi

                _winapi.CreateJunction(str(destination), str(target))
            else:
                target.symlink_to(destination, target_is_directory=True)
            destination.rmdir()
            return set()

        with patch.object(sync_agent_skills, "dotnet_omissions", side_effect=create_broken_link):
            with self.assertRaisesRegex(ValueError, "appeared"):
                sync_agent_skills.copy_source(self.source, target.parent, target.name, True, False)
        self.assertTrue(os.path.lexists(target))
        self.assertFalse(target.exists())
        destination.mkdir()

    def test_settings_reject_file_created_after_initial_check(self):
        path = self.root / "user/settings.json"
        path.parent.mkdir()

        def create_settings(command):
            path.write_bytes(b'{"local":true}')

        with patch.object(sync_agent_skills.shutil, "which", side_effect=create_settings):
            with self.assertRaisesRegex(ValueError, "appeared"):
                sync_agent_skills.doctor_vscode(path, apply=True)
        self.assertEqual(b'{"local":true}', path.read_bytes())
        self.assertFalse(sync_agent_skills.backup_path(path).exists())

    def test_rejects_explicit_backups_in_managed_and_default_roots_with_overrides(self):
        with patch.object(sync_agent_skills, "home", return_value=self.root), fixture_environment(
            CLAUDE_CONFIG_DIR=str(self.root / "custom-claude"), CODEX_HOME=str(self.root / "custom-codex"),
        ):
            for relative in (".cursor/skills-cursor", ".claude/skills", ".claude/plugins", ".codex/skills",
                             ".github/skills", "custom-claude/skills", "custom-claude/plugins", "custom-codex/skills"):
                folder = self.root / relative / "backups"
                with self.subTest(folder=folder), self.assertRaisesRegex(ValueError, "overlap"):
                    self.replace(root=folder)
                self.assertFalse(folder.exists())
        self.assertEqual(b"original", (self.target / "SKILL.md").read_bytes())

    def test_rejects_backup_overlap_and_redirects(self):
        for folder in (self.source / "backup", self.target.parent / "backup", self.root):
            with self.subTest(folder=folder), self.assertRaisesRegex(ValueError, "overlap"):
                self.replace(root=folder)
        alias = self.root / "redirect"
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(self.source), str(alias))
        else:
            alias.symlink_to(self.source, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "redirected"):
            self.replace(root=alias / "other")
        self.assertFalse((self.source / "other").exists())
        self.assertEqual(b"original", (self.target / "SKILL.md").read_bytes())

    def test_settings_use_one_recoverable_file_backup(self):
        path = self.root / "user/settings.json"
        path.parent.mkdir()
        path.write_bytes(b'{"first":true}')
        sync_agent_skills.doctor_vscode(path, apply=True)
        backup = sync_agent_skills.backup_path(path)
        self.assertFalse(backup.is_relative_to(path.parent))
        self.assertEqual(b'{"first":true}', (backup / "previous").read_bytes())
        path.write_bytes(b'{"second":true}')
        with fixture_recycle(self.root) as recycle:
            sync_agent_skills.doctor_vscode(path, apply=False)
            recycle.assert_not_called()
            sync_agent_skills.doctor_vscode(path, apply=True)
            recycle.assert_called_once_with(backup)
        self.assertEqual(b'{"second":true}', (backup / "previous").read_bytes())
        self.assertTrue(json.loads(path.read_bytes())["second"])
        self.assertEqual([backup], list(backup.parent.iterdir()))


class RuntimeSettingsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "master/skills/canvas"
        self.target = self.root / "profile/skills/canvas"
        for folder, version in ((self.source, b"v3"), (self.target, b"v2")):
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_bytes(b"canvas")
            (folder / "entry").write_bytes(version)
            (folder / "renderer").write_bytes(version)

    def test_full_and_update_only_preserve_live_settings_without_reinstalling_old_code(self):
        settings = {"state": b"user settings", "settings.json": b'{"theme":"dark"}',
                    "state.json": b'{"zoom":2}', "preferences.json": b'{"local":true}'}
        for name, data in settings.items():
            (self.target / name).write_bytes(data)
        (self.target / "obsolete.py").write_bytes(b"obsolete code")
        for only_existing in (False, True):
            for no_backup in (False, True):
                target = self.root / f"profile-{only_existing}-{no_backup}/skills/canvas"
                shutil.copytree(self.target, target)

                def sync(apply):
                    return sync_agent_skills.sync_skills_from_master(
                        self.source.parent, target.parent, apply=apply, force=True,
                        only_existing=only_existing, no_backup=no_backup,
                    )[0]

                with self.subTest(only_existing=only_existing, no_backup=no_backup):
                    preview = sync(False)
                    self.assertTrue(preview["changed"])
                    self.assertEqual(b"v2", (target / "entry").read_bytes())
                    backup = sync_agent_skills.backup_path(target)
                    self.assertFalse(backup.exists())
                    self.assertEqual(preview["actions"], sync(True)["actions"])
                    for name in ("entry", "renderer"):
                        self.assertEqual(b"v3", (target / name).read_bytes())
                    for name, data in settings.items():
                        self.assertIn(f"preserve installed settings {target / name}", preview["actions"])
                        self.assertEqual(data, (target / name).read_bytes())
                        self.assertFalse((self.source / name).exists())
                    self.assertFalse((target / "obsolete.py").exists())
                    self.assertEqual(not no_backup, backup.exists())
                    if not no_backup:
                        self.assertEqual(b"user settings", (backup / "previous/state").read_bytes())
                    self.assertFalse(sync(False)["changed"])
                    self.assertFalse(sync(True)["changed"])

    def test_source_settings_win_but_ambiguous_names_block_replacement(self):
        (self.source / "Settings.json").write_bytes(b'{"master":true}')
        (self.target / "settings.json").write_bytes(b'{"local":true}')
        with self.assertRaisesRegex(ValueError, "Ambiguous runtime"):
            sync_agent_skills.copy_source(self.source, self.target.parent, None, True, True, no_backup=True)
        self.assertEqual(b'{"local":true}', (self.target / "settings.json").read_bytes())
        (self.source / "Settings.json").unlink()
        (self.source / "settings.json").write_bytes(b'{"master":true}')
        (self.target / "settings.json").write_bytes(b'{"local":NaN}')
        with self.assertRaisesRegex(ValueError, "Unsafe runtime"):
            sync_agent_skills.copy_source(self.source, self.target.parent, None, True, True, no_backup=True)
        self.assertEqual(b'{"local":NaN}', (self.target / "settings.json").read_bytes())
        (self.target / "settings.json").write_bytes(b'{"local":true}')
        sync_agent_skills.copy_source(self.source, self.target.parent, None, True, True, no_backup=True)
        self.assertEqual(b'{"master":true}', (self.target / "settings.json").read_bytes())

    def test_unsafe_runtime_content_blocks_preview_and_apply(self):
        for name, data in (("state", b"#!/bin/sh\nexit 0"), ("state", b"\x00binary"),
                           ("settings.json", b"invalid"), ("state.json", b"[]")):
            path = self.target / name
            path.write_bytes(data)
            for apply in (False, True):
                with self.subTest(name=name, data=data, apply=apply), self.assertRaisesRegex(ValueError, "Unsafe runtime"):
                    sync_agent_skills.copy_source(self.source, self.target.parent, None, apply, True, no_backup=True)
                self.assertEqual(data, path.read_bytes())
                self.assertEqual(b"v2", (self.target / "entry").read_bytes())
            path.unlink()

    def test_nonfinite_json_constants_block_replacement_before_backup(self):
        backup = sync_agent_skills.backup_path(self.target)
        for name, token in (("settings.json", "NaN"), ("state.json", "Infinity"),
                            ("preferences.json", "-Infinity")):
            path = self.target / name
            data = ('{"values":[{"x":' + token + '}]}').encode()
            path.write_bytes(data)
            for apply in (False, True):
                with self.subTest(name=name, apply=apply), self.assertRaisesRegex(ValueError, "Unsafe runtime"):
                    sync_agent_skills.copy_source(self.source, self.target.parent, None, apply, True)
                self.assertFalse(backup.exists())
                self.assertEqual(data, path.read_bytes())
                self.assertEqual(b"v2", (self.target / "entry").read_bytes())
            path.unlink()
        valid = b'{"values":["NaN","Infinity","-Infinity",0.4e-2]}'
        path.write_bytes(valid)
        sync_agent_skills.copy_source(self.source, self.target.parent, None, True, True)
        self.assertEqual(valid, path.read_bytes())
        self.assertEqual(b"v3", (self.target / "entry").read_bytes())

    def invoke_sync(self, *args):
        command = ["sync-agent-skills", *args, "--target-root", str(self.target.parent), "--apply", "--force"]
        with patch.object(sys, "argv", command), redirect_stdout(io.StringIO()):
            return sync_agent_skills.main()

    def test_invalid_apply_does_not_create_a_lock_or_modify_an_existing_one(self):
        settings = self.target / "preferences.json"
        settings.write_bytes(b'{"x":[-Infinity]}')
        lock = self.target.parent.parent / ".sync-agent-skills.lock"
        for existing in (False, True):
            if existing:
                lock.write_bytes(b"existing")
                original = lock.stat()
            for args in (("sync", "--source", str(self.source)),
                         ("sync-from-master", "--master", str(self.source.parent), "--all"),
                         ("sync-from-master", "--master", str(self.source.parent))):
                with self.subTest(existing=existing, args=args), self.assertRaisesRegex(ValueError, "Unsafe runtime"):
                    self.invoke_sync(*args)
                self.assertEqual(existing, lock.exists())
                if existing:
                    self.assertTrue(os.path.samestat(original, lock.stat()))
                    self.assertEqual(b"existing", lock.read_bytes())
                self.assertEqual(b"v2", (self.target / "entry").read_bytes())
                self.assertEqual(b'{"x":[-Infinity]}', settings.read_bytes())

    def test_preflight_covers_selected_profiles_before_any_replacement(self):
        other = self.root / "other/skills/canvas"
        shutil.copytree(self.target, other)
        (self.target / "settings.json").write_bytes(b'{"x":NaN}')
        args = ["sync-from-master", "--master", str(self.source.parent), "--target-root", str(other.parent)]
        with self.assertRaisesRegex(ValueError, "Unsafe runtime"):
            self.invoke_sync(*args, "--skill", "canvas")
        self.assertFalse(list(self.root.rglob(".sync-agent-skills.lock")))
        self.assertEqual(b"v2", (other / "entry").read_bytes())
        self.assertEqual(0, self.invoke_sync(*args, "--skill", "other"))

    def test_preflight_checks_case_insensitive_destinations_before_earlier_replacements(self):
        installed = self.target.parent / "Palette"
        shutil.copytree(self.target, installed)
        if not (self.target.parent / "palette").is_dir():
            self.skipTest("Requires a case-insensitive profile filesystem")
        shutil.copytree(self.source, self.source.parent / "palette")
        settings = installed / "settings.json"
        settings.write_bytes(b'{"values":[Infinity]}')
        for selection in (("--all",), ("--skill", "canvas", "--skill", "palette")):
            with self.subTest(selection=selection), self.assertRaisesRegex(ValueError, "Unsafe runtime"):
                self.invoke_sync("sync-from-master", "--master", str(self.source.parent), *selection)
            self.assertFalse((self.target.parent.parent / ".sync-agent-skills.lock").exists())
            self.assertEqual(b"v2", (self.target / "entry").read_bytes())
            self.assertEqual(b'{"values":[Infinity]}', settings.read_bytes())

    def test_settings_changed_after_preflight_are_checked_under_lock(self):
        path = self.target / "settings.json"
        path.write_bytes(b"{}")
        original = sync_agent_skills.preflight_settings

        def change_settings(*args):
            original(*args)
            path.write_bytes(b'{"x":Infinity}')

        with patch.object(sync_agent_skills, "preflight_settings", side_effect=change_settings):
            with self.assertRaisesRegex(ValueError, "Unsafe runtime"):
                self.invoke_sync("sync", "--source", str(self.source))
        self.assertTrue((self.target.parent.parent / ".sync-agent-skills.lock").exists())
        self.assertEqual(b"v2", (self.target / "entry").read_bytes())
        self.assertEqual(b'{"x":Infinity}', path.read_bytes())

    def test_linked_or_executable_runtime_state_is_never_copied(self):
        state = self.target / "state"
        outside = self.root / "outside"
        outside.write_bytes(b"user settings")
        os.link(outside, state)
        with self.assertRaisesRegex(ValueError, "Unsafe runtime"):
            sync_agent_skills.copy_source(self.source, self.target.parent, None, True, True, no_backup=True)
        self.assertEqual(b"user settings", outside.read_bytes())
        state.unlink()
        state.write_bytes(b"user settings")
        if os.name == "nt":
            Path(f"{state}:local").write_bytes(b"extra data")
        else:
            state.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "Unsafe runtime"):
            sync_agent_skills.copy_source(self.source, self.target.parent, None, True, True, no_backup=True)
        self.assertEqual(b"v2", (self.target / "entry").read_bytes())


class SyncAgentSkillsTests(unittest.TestCase):
    def test_signed_archive_paths_reject_reserved_windows_names(self) -> None:
        signed_skills = load_sync_helper("signed_skills")
        for part in ("CON", "nul.txt", "COM1", "lpt9.md", "CONIN$"):
            self.assertTrue(signed_skills.is_reserved_windows_part(part), part)
        for part in ("SKILL.md", "console.py", ".gitignore"):
            self.assertFalse(signed_skills.is_reserved_windows_part(part), part)

    def test_codex_cleanup_previews_and_moves_only_legacy_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory)
            shared = profile / ".agents/skills"
            codex = profile / "custom-codex-home"
            legacy = codex / "skills"
            archive = codex / ".retired-profile-skills"
            for folder in (shared / "catch-up", legacy / "catch-up", legacy / "only-local", legacy / ".system"):
                folder.mkdir(parents=True)
                (folder / "SKILL.md").write_text(
                    f"---\nname: {folder.name}\ndescription: example\n---\n", encoding="utf-8",
                )
            (legacy / "catch-up/local-state.json").write_text("preserve", encoding="utf-8")
            (legacy / "catch-up/SKILL.md").write_text(
                "---\nname: catch-up # legacy copy\ndescription: example\n---\n", encoding="utf-8",
            )

            catalog = {
                legacy / "catch-up/SKILL.md": ("catch-up", True),
                shared / "catch-up/SKILL.md": ("catch-up", True),
            }
            with (
                fixture_environment(CODEX_HOME=str(codex)),
                patch.object(sync_agent_skills, "codex_profile_catalogs", return_value=[catalog]),
            ):
                preview = sync_agent_skills.retire_codex_duplicates(shared, apply=False)
                self.assertEqual(["catch-up"], [item["skill"] for item in preview if item["changed"]])
                self.assertFalse(archive.exists())
                self.assertTrue((legacy / "catch-up").is_dir())
                with patch.object(Path, "rename", side_effect=OSError("move interrupted")):
                    failed = sync_agent_skills.retire_codex_duplicates(shared, apply=True)
                self.assertFalse(failed[0]["changed"])
                self.assertTrue((legacy / "catch-up").is_dir())
                self.assertFalse((archive / "catch-up").exists())
                applied = sync_agent_skills.retire_codex_duplicates(shared, apply=True)
                self.assertEqual(["catch-up"], [item["skill"] for item in applied if item["changed"]])
                self.assertFalse(any(item["changed"] for item in sync_agent_skills.retire_codex_duplicates(shared, True)))
                (legacy / "catch-up").mkdir()
                (legacy / "catch-up/SKILL.md").write_text("---\nname: catch-up\n---\n", encoding="utf-8")
                collision = sync_agent_skills.retire_codex_duplicates(shared, apply=True, skill_names=["catch-up"])

            self.assertFalse(collision[0]["changed"])
            self.assertIn("archive destination already exists", collision[0]["actions"][0])
            self.assertEqual("preserve", (archive / "catch-up/local-state.json").read_text())
            self.assertTrue((shared / "catch-up/SKILL.md").is_file())
            self.assertTrue((legacy / "only-local/SKILL.md").is_file())
            self.assertTrue((legacy / ".system/SKILL.md").is_file())

    def test_master_sync_cleans_only_the_shared_profile_and_requested_skills(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory)
            master = profile / "master/skills"
            shared = profile / ".agents/skills"
            other = profile / "other"
            codex = profile / ".codex"
            legacy = codex / "skills"
            for root in (master, legacy):
                for name in ("first", "second"):
                    skill = root / name
                    skill.mkdir(parents=True)
                    (skill / "SKILL.md").write_text(
                        f"---\nname: {name}\ndescription: example\n---\n", encoding="utf-8",
                    )

            def sync(target_root: Path, apply: bool, name: str = "first") -> list[dict]:
                argv = ["sync-agent-skills", "sync-from-master", "--master", str(master),
                        "--target-root", str(target_root), "--skill", name, "--json"]
                if apply:
                    argv.append("--apply")
                output = io.StringIO()
                with patch.object(sys, "argv", argv), redirect_stdout(output):
                    self.assertEqual(0, sync_agent_skills.main())
                return json.loads(output.getvalue())

            catalog = {
                legacy / "first/SKILL.md": ("first", True),
                shared / "first/SKILL.md": ("first", True),
            }
            with (
                patch.object(sync_agent_skills, "home", return_value=profile),
                patch.object(sync_agent_skills, "codex_profile_catalogs", return_value=[catalog]),
            ):
                with fixture_environment(CODEX_HOME=str(codex)):
                    sync(other, apply=True)
                    self.assertTrue((legacy / "first").exists())
                    preview = sync(shared, apply=False)
                    self.assertIn("if Codex discovers the synced replacement", preview[1]["actions"][0])
                    self.assertFalse(shared.exists())
                    self.assertTrue((legacy / "first").exists())
                    sync(shared, apply=True)
                with fixture_environment(CODEX_HOME=str(shared.parent)):
                    results = sync(shared, apply=True, name="second")
                    self.assertTrue(results[0]["changed"])
                    self.assertIn("overlaps", results[1]["actions"][0])

            self.assertFalse((legacy / "first").exists())
            self.assertTrue((legacy / "second").exists())

    def test_codex_cleanup_keeps_legacy_without_an_enabled_match_in_every_profile(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory)
            codex = profile / ".codex"
            legacy = codex / "skills/example"
            shared_root = profile / ".agents/skills"
            shared = shared_root / "example"
            for skill in (legacy, shared):
                skill.mkdir(parents=True)
                (skill / "SKILL.md").write_text(
                    "---\nname: example\ndescription: fixture\n---\n", encoding="utf-8",
                )
            old = legacy / "SKILL.md"
            new = shared / "SKILL.md"
            enabled = {old: ("example", True), new: ("example", True)}
            profile_catalogs = {
                "replacement missing": [{old: ("example", True)}],
                "different name": [{old: ("example", True), new: ("different", True)}],
                "legacy missing": [{new: ("example", True)}],
                "disabled in named profile": [enabled, {**enabled, new: ("example", False)}],
                "catalog unavailable": [],
            }
            for case, catalogs in profile_catalogs.items():
                with (
                    self.subTest(case=case),
                    fixture_environment(CODEX_HOME=str(codex)),
                    patch.object(sync_agent_skills, "codex_profile_catalogs", return_value=catalogs),
                ):
                    result = sync_agent_skills.retire_codex_duplicates(shared_root, apply=True)
                    self.assertFalse(result[0]["changed"])
                    self.assertIn("could not confirm an enabled replacement", result[0]["actions"][0])
                    self.assertTrue(old.is_file())
                    self.assertFalse((codex / ".retired-profile-skills").exists())

            with (
                fixture_environment(CODEX_HOME=str(codex)),
                patch.object(sync_agent_skills, "codex_profile_catalogs", side_effect=ValueError("discovery timed out")),
            ):
                result = sync_agent_skills.retire_codex_duplicates(shared_root, apply=True)
                self.assertFalse(result[0]["changed"])
                self.assertIn("discovery timed out", result[0]["actions"][0])
                self.assertTrue(old.is_file())

    def test_cleanup_checks_default_and_named_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory)
            codex = profile / ".codex"
            codex.mkdir()
            for name in ("config.toml", "lab.config.toml"):
                (codex / name).touch()
            (codex / "work.config.toml").write_text(
                '[[skills.config]]\nname = "example"\nenabled = false\n'
                '[[skills.config]]\npath = "../.agents/skills/example/SKILL.md"\nenabled = true\n',
                encoding="utf-8",
            )
            with (
                patch.object(sync_agent_skills.shutil, "which", return_value="codex"),
                patch.object(sync_agent_skills, "codex_skill_catalog", return_value={}) as catalog,
            ):
                sync_agent_skills.codex_profile_catalogs(codex, profile / ".agents/skills")
                replacement = json.dumps(str(profile.resolve() / ".agents/skills/example/SKILL.md"))
                overrides = 'skills.config=[{enabled = false, name = "example"}, {enabled = true, path = '
                self.assertEqual([
                    ("codex", codex, profile),
                    ("codex", codex, profile, overrides + replacement + "}]"),
                ], [call.args for call in catalog.call_args_list])

    def test_profile_lock_blocks_shared_sync_and_cleanup_until_released(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory)
            shared = profile / ".agents/skills"
            source = profile / "example"
            source.mkdir()
            (source / "SKILL.md").write_text("fixture", encoding="utf-8")
            commands = (
                ["sync", "--source", str(source), "--target-root", str(shared), "--apply"],
                ["sync-from-master", "--master", str(profile), "--target-root", str(shared), "--all", "--apply"],
                ["cleanup-codex-duplicates", "--apply"],
            )
            with patch.object(sync_agent_skills, "home", return_value=profile):
                with sync_agent_skills.profile_write_lock(shared):
                    for command in commands:
                        with patch.object(sys, "argv", ["sync-agent-skills", *command]):
                            with self.assertRaisesRegex(SystemExit, "locked by another operation"):
                                sync_agent_skills.main()
                    self.assertFalse(shared.exists())
                with sync_agent_skills.profile_write_lock(shared):
                    self.assertFalse(shared.exists())

    def test_rejects_escaped_target_names_before_writes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.write_text("keep", encoding="utf-8")
            for name in ("../outside", "..\\outside", "/absolute", "C:\\absolute", "C:relative", "", ".", "..", ".. ", "name.", "NUL", "nested/name"):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    sync_agent_skills.copy_source(source, root / "targets", name, True, True)
            self.assertFalse((root / "targets").exists())
            self.assertEqual("keep", source.read_text(encoding="utf-8"))

    def test_rejects_overlapping_trees(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.mkdir()
            child = source / "child"
            child.mkdir()
            with self.assertRaisesRegex(ValueError, "overlap"):
                sync_agent_skills.copy_source(source, source, "nested", True, True)
            with self.assertRaisesRegex(ValueError, "overlap"):
                sync_agent_skills.copy_source(child, root, "source", True, True)
            self.assertTrue(child.exists())

    def test_no_backup_replaces_target_without_retained_copy(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.mkdir()
            (source / "SKILL.md").write_text("new", encoding="utf-8")
            target_root = root / "installed"
            target = target_root / "source"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("old", encoding="utf-8")

            result = sync_agent_skills.copy_source(source, target_root, None, True, True, no_backup=True)

            self.assertTrue(result["changed"])
            self.assertEqual("new", (target / "SKILL.md").read_text(encoding="utf-8"))
            self.assertEqual(["source"], [item.name for item in target_root.iterdir()])
            self.assertFalse((target_root / ".sync-agent-skills-backups").exists())

    def test_copy_skips_build_caches_and_keeps_untagged_folders(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            write_build_cache(source / "target")
            (source / "__pycache__").mkdir()
            (source / "assets" / "target").mkdir(parents=True)
            (source / "assets" / "target" / "logo.txt").write_text("logo", encoding="utf-8")
            (source / "SKILL.md").write_text("new", encoding="utf-8")
            target = root / "installed" / "source"

            sync_agent_skills.copy_source(source, target.parent, None, True, True)

            self.assertEqual(["SKILL.md", "assets"], sorted(item.name for item in target.iterdir()))
            self.assertTrue((target / "assets" / "target" / "logo.txt").is_file())
            self.assertTrue((source / "target" / "output.bin").is_file())
            repeat = sync_agent_skills.copy_source(source, target.parent, None, True, True)
            self.assertEqual(["target already matches source"], repeat["actions"])

    def test_comparison_ignores_caches_but_not_folders_that_replace_them(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / "source", Path(directory) / "target"
            for skill in (source, target):
                skill.mkdir()
                (skill / "SKILL.md").write_text("same", encoding="utf-8")
            write_build_cache(target / "target")
            self.assertTrue(sync_agent_skills.paths_identical(source, target))
            write_build_cache(source / "target", "other output")
            self.assertTrue(sync_agent_skills.paths_identical(source, target))
            (source / "target" / "CACHEDIR.TAG").write_text("not a cache tag", encoding="utf-8")
            self.assertFalse(sync_agent_skills.paths_identical(source, target))

    def test_copy_and_comparison_ignore_only_recognized_dotnet_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / "source", Path(directory) / "installed/source"
            obj = write_dotnet_project(source / "tools")
            ordinary = source / "assets/obj"
            ordinary.mkdir(parents=True)
            (ordinary / "project.assets.json").write_bytes(b"ordinary")
            sync_agent_skills.copy_source(source, target.parent, None, True, True)
            self.assertFalse((target / "tools/obj").exists())
            self.assertEqual(b"ordinary", (target / "assets/obj/project.assets.json").read_bytes())
            self.assertTrue(sync_agent_skills.paths_identical(source, target))
            self.assertTrue(sync_agent_skills.paths_identical(target, source))
            (obj / "Debug/net8.0/local.dll").write_bytes(b"runtime")
            (obj / "notes.md").write_bytes(b"notes")
            self.assertFalse(sync_agent_skills.paths_identical(source, target))
            sync_agent_skills.copy_source(source, target.parent, None, True, True)
            self.assertEqual(b"runtime", (target / "tools/obj/Debug/net8.0/local.dll").read_bytes())
            self.assertEqual(b"notes", (target / "tools/obj/notes.md").read_bytes())
            self.assertFalse((target / "tools/obj/project.assets.json").exists())
            self.assertTrue(sync_agent_skills.paths_identical(source, target))
            (obj / ".skill-signature.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "receipts cannot be copied"):
                sync_agent_skills.copy_source(source, target.parent, None, True, True)

    def test_fixture_git_preserves_empty_config_values_across_profile_overrides(self):
        index = int(os.environ.get("GIT_CONFIG_COUNT", "0"))
        config = {
            "GIT_CONFIG_COUNT": str(index + 1),
            f"GIT_CONFIG_KEY_{index}": "fixture.empty",
            f"GIT_CONFIG_VALUE_{index}": "",
        }
        with tempfile.TemporaryDirectory() as directory, fixture_environment(**config):
            root = Path(directory)
            with fixture_environment(CODEX_HOME=directory):
                self.assertEqual(directory, os.environ["CODEX_HOME"])
            fixture_git(root, "init")
            fixture_git(root, "config", "--get", "fixture.empty")

    def test_git_tracked_files_inside_generated_obj_are_compared_and_copied(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / "master/source", Path(directory) / "installed/source"
            obj = write_dotnet_project(source / "tools")
            fixture_git(source.parent, "init")
            tracked = "tools/obj/Debug/net8.0/Tool.AssemblyInfo.cs"
            (obj / "tags").write_bytes(b"tracked tags")
            fixture_git(source, "add", "-f", tracked, "tools/obj/project.assets.json",
                        "tools/obj/Tool.csproj.nuget.g.props", "tools/obj/tags")
            sync_agent_skills.copy_source(source, target.parent, None, True, True)
            self.assertEqual(b"generated", (target / tracked).read_bytes())
            self.assertFalse((target / "tools/obj/project.nuget.cache").exists())
            self.assertTrue((obj / "project.nuget.cache").is_file())
            self.assertTrue(sync_agent_skills.paths_identical(source, target))
            tags = target / "tools/obj/tags"
            self.assertEqual(b"tracked tags", tags.read_bytes())
            tags.write_bytes(b"edited tags")
            self.assertFalse(sync_agent_skills.paths_identical(source, target))
            self.assertTrue(sync_agent_skills.copy_source(source, target.parent, None, True, True)["changed"])
            self.assertEqual(b"tracked tags", tags.read_bytes())
            (target / tracked).write_bytes(b"edited")
            self.assertFalse(sync_agent_skills.paths_identical(source, target))

    def test_no_backup_restores_target_when_copy_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.mkdir()
            (source / "SKILL.md").write_text("new", encoding="utf-8")
            target_root = root / "installed"
            target = target_root / "source"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("old", encoding="utf-8")

            with patch.object(sync_agent_skills.shutil, "copytree", side_effect=OSError("copy failed")):
                with self.assertRaisesRegex(OSError, "copy failed"):
                    sync_agent_skills.copy_source(source, target_root, None, True, True, no_backup=True)

            self.assertEqual("old", (target / "SKILL.md").read_text(encoding="utf-8"))
            self.assertEqual(["source"], [item.name for item in target_root.iterdir()])

    def test_invalid_external_pointer_preserves_installation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "master/graph"
            source.mkdir(parents=True)
            (source / "SKILL.md").write_text("stub", encoding="utf-8")
            (source / "external-source.json").write_text('{}', encoding="utf-8")
            installed = root / "target/graph"
            installed.mkdir(parents=True)
            (installed / "SKILL.md").write_text("full implementation", encoding="utf-8")
            with self.assertRaises(ValueError):
                sync_agent_skills.sync_skills_from_master(source.parent, installed.parent, apply=True, force=True)
            self.assertEqual("full implementation", (installed / "SKILL.md").read_text(encoding="utf-8"))

    def make_external_fixture(self, root: Path):
        upstream = root / "upstream"
        upstream.mkdir()
        fixture_git(upstream, "init")
        (upstream / "SKILL.md").write_text("---\nname: graph\ndescription: full graph\n---\n", encoding="utf-8")
        (upstream / "engine.py").write_text("VERSION = 1\n", encoding="utf-8")
        nested = upstream / ".agents/skills/duplicate"
        nested.mkdir(parents=True)
        (nested / "SKILL.md").write_text("development skill", encoding="utf-8")
        self.commit_fixture(upstream)
        pointer = root / "master/graph"
        pointer.mkdir(parents=True)
        (pointer / "SKILL.md").write_text("pointer only", encoding="utf-8")
        manifest = {"repository": "https://example.test/graph.git", "management": "external",
                    "required_files": ["SKILL.md", "engine.py"]}
        (pointer / "external-source.json").write_text(json.dumps(manifest), encoding="utf-8")
        real_git = sync_agent_skills.run_git

        def local_git(*args):
            return real_git(*(str(upstream) if arg == manifest["repository"] else arg for arg in args))

        return pointer, upstream, local_git

    def commit_fixture(self, upstream: Path):
        fixture_git(upstream, "add", ".")
        fixture_git(upstream, "-c", "user.name=Test", "-c", "user.email=test@example.test",
                    "-c", "commit.gpgsign=false", "commit", "-m", "fixture")

    def test_external_sync_resolves_latest_with_backup_and_no_nested_skills(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pointer, upstream, local_git = self.make_external_fixture(root)
            target = root / "installed/graph"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("old installation", encoding="utf-8")
            backups = root / "backups"
            with patch.object(sync_agent_skills, "run_git", side_effect=local_git):
                dry = sync_agent_skills.copy_source(pointer, target.parent, None, False, True, backups)
                self.assertTrue(dry["changed"])
                self.assertEqual("old installation", (target / "SKILL.md").read_text())
                self.assertFalse(backups.exists())
                refused = sync_agent_skills.copy_source(pointer, target.parent, None, True, False, backups)
                self.assertFalse(refused["changed"])
                self.assertEqual("old installation", (target / "SKILL.md").read_text())
                first = sync_agent_skills.copy_source(pointer, target.parent, None, True, True, backups)
                self.assertTrue(first["changed"])
                self.assertTrue((target / "engine.py").is_file())
                self.assertFalse((target / ".agents").exists())
                self.assertFalse((target / ".git").exists())
                self.assertFalse((target / "external-source.json").exists())
                backup = sync_agent_skills.backup_path(target, backups)
                self.assertEqual("old installation", (backup / "previous/SKILL.md").read_text())
                self.assertFalse(sync_agent_skills.copy_source(pointer, target.parent, None, True, True, backups)["changed"])
                (upstream / "engine.py").write_text("VERSION = 2\n", encoding="utf-8")
                self.commit_fixture(upstream)
                manifest_file = pointer / "external-source.json"
                manifest = json.loads(manifest_file.read_text())
                manifest["revision"] = first["external_source"]["revision"]
                manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
                pinned = sync_agent_skills.copy_source(pointer, target.parent, None, True, True, backups)
                self.assertFalse(pinned["changed"])
                manifest.pop("revision")
                manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
                with fixture_recycle(root):
                    updated = sync_agent_skills.copy_source(pointer, target.parent, None, True, True, backups)
                self.assertEqual([backup], list(backups.iterdir()))
                self.assertEqual("VERSION = 1\n", (backup / "previous/engine.py").read_text())
                self.assertNotEqual(first["external_source"]["revision"], updated["external_source"]["revision"])
                self.assertEqual("VERSION = 2\n", (target / "engine.py").read_text())
                self.assertEqual(updated["external_source"], json.loads((target / ".skill-source.json").read_text()))
                self.assertTrue((pointer / "external-source.json").is_file())

    def test_missing_external_resource_leaves_existing_skill_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pointer, upstream, local_git = self.make_external_fixture(root)
            (upstream / "engine.py").unlink()
            self.commit_fixture(upstream)
            target = root / "installed/graph"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("preserve", encoding="utf-8")
            with patch.object(sync_agent_skills, "run_git", side_effect=local_git), self.assertRaisesRegex(ValueError, "missing required"):
                sync_agent_skills.copy_source(pointer, target.parent, None, True, True)
            self.assertEqual("preserve", (target / "SKILL.md").read_text())
            self.assertFalse((target.parent / ".sync-agent-skills-backups").exists())

    def test_external_manifest_rejects_escaping_requirements_and_self_installation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pointer, _, _ = self.make_external_fixture(root)
            manifest_file = pointer / "external-source.json"
            manifest = json.loads(manifest_file.read_text())
            manifest["required_files"] = ["../outside"]
            manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
            with patch.object(sync_agent_skills, "run_git") as git:
                with self.assertRaisesRegex(ValueError, "stay inside"):
                    sync_agent_skills.copy_source(pointer, root / "target", None, True, True)
                git.assert_not_called()
            with self.assertRaisesRegex(ValueError, "canonical pointer"):
                sync_agent_skills.copy_source(pointer, pointer.parent, None, True, True)

    def test_load_json_object_accepts_jsonc(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            settings_path = Path(temporary_directory) / "settings.json"
            settings_path.write_text(
                '{\n  // Keep this comment\n  "custom.url": "https://example.com/a//b",\n}\n',
                encoding="utf-8",
            )
            settings, is_jsonc = sync_agent_skills.load_json_object(settings_path)
            self.assertTrue(is_jsonc)
            self.assertEqual("https://example.com/a//b", settings["custom.url"])

    def test_doctor_adds_only_agents_skill_location(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            settings_path = Path(temporary_directory) / "settings.json"
            settings_path.write_text(
                '{"chat.agentSkillsLocations": {"custom/skills": true}}',
                encoding="utf-8",
            )
            result = sync_agent_skills.doctor_vscode(settings_path, apply=False)
            locations = result["effective_agent_skills_locations"]
            self.assertEqual({"custom/skills": True, "~/.agents/skills": True}, locations)
            self.assertNotIn("~/.codex/skills", locations)

    def test_default_roots_use_agents_not_codex(self) -> None:
        with fixture_environment(CODEX_HOME=r"C:\codex-home"):
            roots = sync_agent_skills.default_roots()
        self.assertEqual(sync_agent_skills.home() / ".agents" / "skills", roots["agents-skills"])
        self.assertNotIn("codex-skills", roots)
        self.assertTrue(all(".codex" not in Path(path).parts for path in roots.values()))

    def test_default_roots_follow_claude_config_dir(self) -> None:
        for configured, expected in (("claude-config", Path("claude-config")),
                                     ("", sync_agent_skills.home() / ".claude")):
            with fixture_environment(CLAUDE_CONFIG_DIR=configured):
                roots = sync_agent_skills.default_roots()
            self.assertEqual(expected, roots["claude"])
            self.assertEqual(expected / "skills", roots["claude-skills"])

    def test_doctor_refuses_to_rewrite_jsonc(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            settings_path = Path(temporary_directory) / "settings.json"
            settings_path.write_text('{\n  // comment\n  "chat.useAgentSkills": false,\n}\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "refusing to rewrite JSONC"):
                sync_agent_skills.doctor_vscode(settings_path, apply=True)

    def test_cli_rejects_repository_sync_option(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            result = subprocess.run(
                fixture_cli_command("sync-from-master", "--master", str(root), "--target-root", str(root / "profile"),
                                    "--target-repo", str(root / "project"), "--apply"),
                capture_output=True, text=True,
            )
            self.assertEqual(2, result.returncode)
            self.assertIn("unrecognized arguments: --target-repo", result.stderr)
            self.assertEqual([], list(root.iterdir()))

    def test_cli_updates_only_explicit_profile_root(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            master = root / "master"
            profile = root / "user" / ".agents" / "skills"
            project = root / "project" / ".cursor" / "skills"
            for skills_root, version in ((master / "skills", "new"), (project, "keep")):
                skill_dir = skills_root / "sample-skill"
                skill_dir.mkdir(parents=True)
                (skill_dir / "SKILL.md").write_text(
                    f"---\nname: sample-skill\ndescription: {version}\n---\n",
                    encoding="utf-8",
                )
            result = subprocess.run(
                fixture_cli_command("sync-from-master", "--master", str(master), "--target-root", str(profile),
                                    "--all", "--apply", "--json"),
                capture_output=True, text=True, cwd=root,
            )
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(1, len(json.loads(result.stdout)))
            self.assertIn("new", (profile / "sample-skill" / "SKILL.md").read_text(encoding="utf-8"))
            self.assertIn("keep", (project / "sample-skill" / "SKILL.md").read_text(encoding="utf-8"))

    def test_sync_skills_from_master_dry_run_and_apply(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temp_path = Path(temporary_directory)
            master_skills = temp_path / "master" / "skills"
            master_skills.mkdir(parents=True)
            master_skill = master_skills / "my-skill"
            master_skill.mkdir()
            (master_skill / "SKILL.md").write_text("---\nname: my-skill\ndescription: v2\n---\n", encoding="utf-8")

            target_root = temp_path / "target" / ".cursor" / "skills"
            target_root.mkdir(parents=True)
            target_skill = target_root / "my-skill"
            target_skill.mkdir()
            (target_skill / "SKILL.md").write_text("---\nname: my-skill\ndescription: v1\n---\n", encoding="utf-8")

            # Dry-run test
            dry_results = sync_agent_skills.sync_skills_from_master(
                master_skills_dir=master_skills,
                target_root=target_root,
                apply=False,
                force=True,
            )
            self.assertEqual(1, len(dry_results))
            self.assertTrue(dry_results[0]["changed"])
            self.assertIn("v1", (target_skill / "SKILL.md").read_text(encoding="utf-8"))

            # Apply test
            apply_results = sync_agent_skills.sync_skills_from_master(
                master_skills_dir=master_skills,
                target_root=target_root,
                apply=True,
                force=True,
            )
            self.assertEqual(1, len(apply_results))
            self.assertTrue(apply_results[0]["changed"])
            self.assertIn("v2", (target_skill / "SKILL.md").read_text(encoding="utf-8"))
            backup = sync_agent_skills.backup_path(target_skill)
            self.assertEqual([backup], list(backup.parent.iterdir()))
            self.assertFalse(backup.is_relative_to(target_root))
            self.assertIn("v1", (backup / "previous/SKILL.md").read_text(encoding="utf-8"))

            # No-op re-run test
            noop_results = sync_agent_skills.sync_skills_from_master(
                master_skills_dir=master_skills,
                target_root=target_root,
                apply=True,
                force=True,
            )
            self.assertEqual(1, len(noop_results))
            self.assertFalse(noop_results[0]["changed"])
            self.assertIn("target already matches source", noop_results[0]["actions"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--fixture-cli"]:
        sys.argv[:2] = [str(MODULE_PATH)]
        sys.path.insert(0, str(MODULE_PATH.parent))
        with fixture_rollback_trash():
            raise SystemExit(sync_agent_skills.main())
    unittest.main()
