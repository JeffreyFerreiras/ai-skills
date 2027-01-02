import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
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
            self.assertEqual("ai-skills", json.loads(archive.read(plugin.MANIFEST_PATH))["name"])
            self.assertEqual(b"demo\n", archive.read("skills/demo/SKILL.md"))

    def test_rejects_extra_manifest_and_missing_skill_file(self):
        for extra in ("skills/demo/plugin.json", "skills/empty/notes.md"):
            with self.subTest(extra=extra):
                self.commit({"skills/demo/SKILL.md": "demo\n", extra: "{}"})
                with self.assertRaises(ValueError):
                    plugin.build(self.root, self.root / "out.zip")
                self.git("rm", "-qr", extra)

    def test_flags_machine_dependencies(self):
        files = {
            "skills/local/SKILL.md": b"```powershell\nssh host\n```",
            "skills/local/scripts/run.ps1": b"",
            "skills/portable/SKILL.md": b"Review the diff.",
        }
        self.assertEqual({"local": ["Windows commands", "files on this PC"]}, plugin.cloud_flags(files))


if __name__ == "__main__":
    unittest.main()
