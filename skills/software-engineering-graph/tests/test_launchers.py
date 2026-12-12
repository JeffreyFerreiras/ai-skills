"""Compare the public launchers with the actual release binaries."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import native


class LauncherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binaries = native.build()

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.env = dict(os.environ, SOFTWARE_ENGINEERING_GRAPH_HOME=str(self.root / "runtime"))

    def compare(self, name, args, expected):
        def invoke(command):
            return subprocess.run([*command, *args], capture_output=True, cwd=self.root,
                                  env=self.env, timeout=60)

        direct = invoke([self.binaries[name]])
        self.assertEqual(direct.returncode, expected, direct.stderr)
        launched = invoke([sys.executable, "-B", SCRIPTS / f"{name}.py"])
        self.assertEqual(launched.returncode, direct.returncode, launched.stderr)
        self.assertEqual(launched.stdout, direct.stdout)
        self.assertEqual(launched.stderr, direct.stderr)
        return launched.stdout

    def test_help_and_usage_errors(self):
        for name in native.COMMANDS:
            with self.subTest(command=name, case="help"):
                self.assertIn(b"usage:", self.compare(name, ["--help"], 0))
            with self.subTest(command=name, case="invalid"):
                self.compare(name, ["--invalid-option"], 2)

    def test_missing_repository(self):
        output = self.compare("graphctl", ["--repo", "missing", "policy"], 5)
        self.assertEqual(json.loads(output)["code"], "IO_OR_TRANSACTION_FAILURE")

    def test_helper_paths_with_spaces(self):
        args = ["status", "--context", "missing context.json", "--register", "missing register.json"]
        output = self.compare("helper-register", args, 5)
        self.assertEqual(json.loads(output)["code"], "IO_FAILURE")

    def test_relative_repository_with_spaces(self):
        repo = "demo with spaces"
        subprocess.run(["git", "init", "-q", repo], cwd=self.root, check=True)
        output = self.compare("graphctl", ["--repo", repo, "policy"], 0)
        self.assertEqual(json.loads(output)["code"], "POLICY_LOADED")


if __name__ == "__main__":
    unittest.main()
