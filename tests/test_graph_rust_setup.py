"""Packaging and failure boundaries for the canonical Rust graph."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/software-engineering-graph"
SPEC = importlib.util.spec_from_file_location("native", SKILL / "scripts/native.py")
native = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(native)


class GraphPackageTests(unittest.TestCase):
    def test_single_graph_package(self):
        self.assertFalse((ROOT / "experiments/graph-engine-rust/Cargo.toml").exists())
        self.assertFalse((SKILL / "graph_engine").exists())
        self.assertTrue((SKILL / "Cargo.lock").is_file())
        self.assertTrue((SKILL / "compat/unicode-tables.bin").is_file())
        for name in native.COMMANDS:
            self.assertTrue((SKILL / "src/commands" / f"{name}.rs").is_file())
        self.assertFalse(native.target_dir().is_relative_to(SKILL))

    def test_package_hygiene(self):
        forbidden = []
        for path in SKILL.rglob("*"):
            relative = path.relative_to(SKILL)
            if relative.parts[0] in {"policies", "state", "target"}:
                continue
            name = path.name.lower()
            if (name in {"__pycache__", ".pytest_cache", ".venv", "venv", ".tox", ".mypy_cache",
                         ".ruff_cache", ".nox", "htmlcov", "dist", "build", "node_modules", ".env", ".coverage"}
                    or name.startswith((".coverage.", ".env.")) or ".sqlite3-" in name
                    or name.endswith((".egg-info", "~", ".pyc", ".pyo", ".pyd", ".db", ".sqlite", ".sqlite3",
                                      ".key", ".pem", ".crt", ".cer", ".p12", ".pfx", ".tmp", ".temp", ".bak", ".exe"))):
                forbidden.append(relative.as_posix())
        self.assertEqual(forbidden, [])

    def test_failed_build_never_launches_a_stale_binary(self):
        with patch.object(native.os, "execv") as launch:
            for result in [subprocess.CompletedProcess([], 1, b""),
                           subprocess.CompletedProcess([], 0, b"")]:
                with patch.object(native.subprocess, "run", return_value=result), self.assertRaises(SystemExit):
                    native.launch("graphctl")
            with patch.object(native.subprocess, "run", side_effect=FileNotFoundError), self.assertRaises(SystemExit):
                native.launch("graphctl")
            launch.assert_not_called()

    def test_cargo_builds_locked_commands_and_preserves_arguments(self):
        records = [dict(reason="compiler-artifact", target=dict(name=name), executable=f"/cache/{name}")
                   for name in native.COMMANDS]
        result = subprocess.CompletedProcess([], 0, "\n".join(map(json.dumps, records)).encode())
        with patch.object(sys, "argv", ["graphctl.py", "--repo", "repo with spaces", "policy"]), \
                patch.object(native.subprocess, "run", return_value=result) as run, \
                patch.object(native.os, "execv") as launch:
            native.launch("graphctl")
        self.assertEqual(run.call_args.kwargs["cwd"], SKILL)
        self.assertIn("--locked", run.call_args.args[0])
        launch.assert_called_once_with("/cache/graphctl", ["/cache/graphctl", "--repo", "repo with spaces", "policy"])
