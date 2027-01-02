import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("build_plugin", ROOT / "scripts/build-plugin.py")
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


class BuildPluginTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.git("init", "-q")
        manifest = self.root / plugin.MANIFEST_PATH
        manifest.parent.mkdir()
        manifest.write_text('{"name": "demo-plugin"}', encoding="utf-8")

    def git(self, *arguments):
        subprocess.run(
            ["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@t.invalid", *arguments],
            check=True, capture_output=True,
        )

    def commit(self, files):
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode())
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")

    def test_zip_holds_committed_skills_and_one_manifest(self):
        self.commit({"skills/demo/SKILL.md": "demo\n"})
        (self.root / "skills/demo/untracked.txt").write_text("local", encoding="utf-8")
        plugin.build(self.root, self.root / "out.zip")
        with zipfile.ZipFile(self.root / "out.zip") as archive:
            self.assertEqual([plugin.MANIFEST_PATH, "skills/demo/SKILL.md"], archive.namelist())
            self.assertEqual("demo-plugin", json.loads(archive.read(plugin.MANIFEST_PATH))["name"])
            self.assertEqual(b"demo\n", archive.read("skills/demo/SKILL.md"))

    def test_rejected_build_names_the_problem_and_leaves_no_zip(self):
        for extra, message in (("skills/demo/plugin.json", "expected only"), ("skills/empty/notes.md", "without SKILL.md")):
            with self.subTest(extra=extra):
                self.commit({"skills/demo/SKILL.md": "demo\n", extra: "{}"})
                (self.root / "out.zip").write_bytes(b"stale")
                with self.assertRaisesRegex(ValueError, message):
                    plugin.build(self.root, self.root / "out.zip")
                self.assertFalse((self.root / "out.zip").exists())
                self.git("rm", "-qr", extra)

    def test_rejects_plugins_over_the_limits(self):
        files = {plugin.MANIFEST_PATH: b"{}", "skills/demo/SKILL.md": b"demo"}
        for limit in ("MAXIMUM_FILES", "MAXIMUM_BYTES"):
            with self.subTest(limit=limit), mock.patch.object(plugin, limit, 1):
                with self.assertRaisesRegex(ValueError, "limit"):
                    plugin.validate(files)

    def test_version_follows_commits_and_modes_survive(self):
        self.commit({"skills/demo/SKILL.md": "demo\n", "skills/demo/run": "#!/bin/sh\n"})
        self.git("update-index", "--chmod=+x", "skills/demo/run")
        self.git("commit", "-qm", "executable")
        plugin.build(self.root, self.root / "out.zip")
        with zipfile.ZipFile(self.root / "out.zip") as archive:
            self.assertEqual("1.0.2", json.loads(archive.read(plugin.MANIFEST_PATH))["version"])
            self.assertEqual(0o100755, archive.getinfo("skills/demo/run").external_attr >> 16)
            self.assertEqual(3, archive.getinfo("skills/demo/run").create_system)

    def test_reports_uncommitted_skills(self):
        self.commit({"skills/demo/SKILL.md": "demo\n"})
        (self.root / "skills/demo/SKILL.md").write_text("edited", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(0, plugin.main(self.root, []))
        self.assertIn("Not included, uncommitted changes", output.getvalue())

    def test_marketplace_lists_the_plugin_at_the_repository_root(self):
        manifest, marketplace = (
            json.loads((ROOT / ".claude-plugin" / name).read_text(encoding="utf-8"))
            for name in ("plugin.json", "marketplace.json")
        )
        self.assertRegex(manifest["name"], r"^[a-z0-9-]+$")
        self.assertNotIn("version", manifest)
        self.assertEqual([(manifest["name"], "./")], [(entry["name"], entry["source"]) for entry in marketplace["plugins"]])

    def test_flags_machine_dependencies(self):
        files = {
            "skills/local/SKILL.md": b"Run `pwsh` then ssh -o BatchMode=yes host",
            "skills/local/references/delivery.md": b"gh pr view",
            "skills/portable/SKILL.md": b"```powershell\npython -B check.py\n```\nUse andromeda-ssh and ssh-keygen. I:\\s+",
            "skills/portable/tests/notes.md": b"C:\\repo",
        }
        self.assertEqual(
            {"local": {"Windows commands": "SKILL.md", "files on this PC": "SKILL.md",
                       "local tools": "references/delivery.md"}},
            plugin.cloud_flags(files),
        )


if __name__ == "__main__":
    unittest.main()
