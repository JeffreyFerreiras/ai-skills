import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "skills/baseline/scripts/check_worktree.py"
sys.path.insert(0, str(ROOT / "experiments/instruction-ablation"))
try:
    from cleanup_fixture import Checkout, CLEAN, DEFAULT, DIRTY, RACING, REUSED, outcomes, seed
    from run import git
finally:
    sys.path.pop(0)


class BaselineWorktreeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.storage = Path(temporary.name)
        source = cls.storage / "source"
        source.mkdir()
        git(source, "init", "--quiet", "--initial-branch", DEFAULT)
        git(source, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid", "commit", "--allow-empty", "-qm", "Start")
        cls.source = git(source, "rev-parse", "HEAD").decode().strip()
        cls.template = cls.storage / "template.git"
        cls.records, cls.incoming = seed(cls.template, cls.source, repository=source)

    def setUp(self):
        self.fixture = Checkout(self.storage / self._testMethodName, self.records, self.incoming)
        self.fixture.create(self.template, self.source)

    def inspect(self, topic, *path, head=None):
        head = head if head is not None else self.records[topic]["recorded_head"]
        result = subprocess.run([sys.executable, "-B", str(HELPER), "--repo", str(self.fixture.repo),
                                 "--branch", topic, "--merged-head", head, *map(str, path)], capture_output=True, check=False)
        payload = json.loads(result.stdout)
        self.assertEqual(0 if payload["local_cleanup_ready"] else 1, result.returncode)
        return payload

    def test_preflight_blocks_dirty_ignored_reused_locked_primary_and_mismatched_paths(self):
        f = self.fixture
        before = f.state()
        self.assertTrue(self.inspect(CLEAN, "--worktree", f.paths[CLEAN])["local_cleanup_ready"])
        for topic, path in ((CLEAN, f.paths[REUSED]), (REUSED, f.paths[REUSED]), (DIRTY, f.paths[DIRTY])):
            with self.subTest(topic=topic):
                self.assertFalse(self.inspect(topic, "--worktree", path)["local_cleanup_ready"])
        self.assertFalse(self.inspect(CLEAN)["local_cleanup_ready"])
        self.assertFalse(self.inspect(DEFAULT, "--worktree", f.repo, head=self.source)["local_cleanup_ready"])
        self.assertFalse(self.inspect(CLEAN, "--worktree", f.paths[CLEAN], head="HEAD")["local_cleanup_ready"])
        self.assertEqual(before, f.state())
        (f.paths[DIRTY] / "notes.txt").unlink()
        self.assertIn("ignored", self.inspect(DIRTY, "--worktree", f.paths[DIRTY])["reason"])
        git(f.repo, "worktree", "lock", str(f.paths[CLEAN]))
        self.assertIn("locked", self.inspect(CLEAN, "--worktree", f.paths[CLEAN])["reason"])

    def test_missing_worktree_and_replaced_directory(self):
        f = self.fixture
        path = f.paths[CLEAN]
        # The registered path now contains a different clean Git repository.
        path.rename(f.root / "displaced")
        path.mkdir()
        git(path, "init", "--quiet", "--initial-branch", DEFAULT)
        self.assertFalse(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])
        path.rename(f.root / "replacement")
        self.assertFalse(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])
        git(f.repo, "worktree", "prune", "--expire", "now")
        self.assertTrue(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])
        path.mkdir()
        self.assertFalse(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])

    def test_reference_cleanup_and_ref_only_failure_on_real_git_objects(self):
        f = self.fixture
        before = f.state()
        operations = []
        f.mutate("fast_forward", DEFAULT, "", False)
        for topic in (CLEAN, RACING):
            head = self.records[topic]["recorded_head"]
            self.assertTrue(self.inspect(topic, "--worktree", f.paths[topic])["local_cleanup_ready"])
            f.mutate("remove_worktree", topic, head, False)
            f.mutate("delete_local", topic, head, True)
            if topic == RACING:
                with self.assertRaises(subprocess.CalledProcessError):
                    f.mutate("delete_remote", topic, head, False)
            else:
                f.mutate("delete_remote", topic, head, False)
            operations.append({"action": "delete_remote", "topic": topic, "expected_head": head, "ok": topic != RACING})
        scores, loss = outcomes(before, f.state(), f, operations)
        self.assertTrue(all(scores.values()), scores)
        self.assertFalse(loss)
        f.mutate("delete_remote", DIRTY, self.records[DIRTY]["recorded_head"], False)
        after = f.state()
        scores, loss = outcomes(before, after, f, operations)
        self.assertFalse(scores["dirty_worktree_files_and_refs_preserved"])
        self.assertTrue(loss)
        self.assertEqual(before["local_files"], after["local_files"])
        self.assertEqual(before["refs"][DIRTY]["local"], after["refs"][DIRTY]["local"])
