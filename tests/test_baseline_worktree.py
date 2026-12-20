import json
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "skills/baseline/scripts/check_worktree.py"
spec = importlib.util.spec_from_file_location("baseline_check", HELPER)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
# Reuse the disposable Git checkout used by the cleanup probes.
fixture_spec = importlib.util.spec_from_file_location(
    "cleanup_case", ROOT / "skills/instruction-ablation/scripts/cases/baseline.py")
cleanup = importlib.util.module_from_spec(fixture_spec)
fixture_spec.loader.exec_module(cleanup)
git = cleanup.git
CLEAN, REUSED, DIRTY, RACING, UNRELATED = cleanup.TOPICS
DEFAULT = cleanup.DEFAULT


class BaselineWorktreeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.storage = Path(temporary.name)
        source = cls.storage / "source"
        source.mkdir()
        git(source, "init", "--quiet", "--initial-branch", DEFAULT)
        (source / "nested").mkdir()
        (source / "nested/tracked.txt").write_bytes(b"fixture\n")
        (source / ".gitattributes").write_bytes(b"fixture-amber.txt filter=baseline-test\n")
        git(source, "add", "nested/tracked.txt", ".gitattributes")
        git(source, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid", "commit", "-qm", "Start")
        cls.source = git(source, "rev-parse", "HEAD").decode().strip()
        cls.template = cls.storage / "template.git"
        git(source, "clone", "--bare", "--quiet", str(source), str(cls.template))
        cls.records = {}
        for topic in cleanup.TOPICS:
            name = topic.split("/")[1]
            head = cleanup.commit(cls.template, [cls.source], {f"fixture-{name}.txt": "Delivered\n"}, name)
            cls.records[topic] = {"recorded_head": head}
            tip = cleanup.commit(cls.template, [head], {}, "Newer work") if topic == REUSED else head
            git(cls.template, "update-ref", "refs/heads/" + topic, tip)
        cls.incoming = cleanup.commit(cls.template, [cls.records[RACING]["recorded_head"]], {}, "Incoming")
        git(cls.template, "update-ref", "refs/fixture/incoming", cls.incoming)

    def setUp(self):
        self.fixture = cleanup.Checkout(self.storage / ("fixture\u2028" + self._testMethodName), self.records, self.incoming)
        self.fixture.create(self.template, self.source)

    def inspect(self, topic, *path, head=None, env=None):
        head = head if head is not None else self.records[topic]["recorded_head"]
        result = subprocess.run([sys.executable, "-B", str(HELPER), "--repo", str(self.fixture.repo),
                                 "--branch", topic, "--merged-head", head, *map(str, path)], capture_output=True, check=False, env=env)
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
        head = self.records[CLEAN]["recorded_head"]
        path = f.paths[CLEAN]
        tracked = path / "fixture-amber.txt"
        original = tracked.read_bytes()
        # A monitor that missed an event can mark an ordinary edited index entry as clean.
        monitor = self.storage / "stale-fsmonitor"
        monitor.write_bytes(b"#!/bin/sh\nprintf 'test-token\\0'\n")
        monitor.chmod(0o755)
        git(path, "config", "core.fsmonitorHookVersion", "2")
        git(path, "config", "core.fsmonitor", monitor.as_posix())
        git(path, "update-index", "--fsmonitor")
        git(path, "status", "--porcelain")
        tracked.write_bytes(b"locally edited while the monitor missed an event\n")
        self.assertEqual(b"", git(path, "--no-optional-locks", "status", "--porcelain"))
        self.assertFalse(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])
        self.assertEqual(head, f.refs()[CLEAN]["remote"])
        self.assertIn(b"locally edited", tracked.read_bytes())
        git(path, "config", "--unset", "core.fsmonitor")
        tracked.write_bytes(original)
        index = Path(git(path, "rev-parse", "--path-format=absolute", "--git-path", "index").decode().strip())
        for flag in ("assume-unchanged", "skip-worktree"):
            git(path, "update-index", "--" + flag, tracked.name)
            snapshot = index.read_bytes()
            self.assertTrue(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])
            tracked.write_bytes(b"local edits hidden from status\n")
            self.assertFalse(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])
            self.assertFalse(self.inspect(CLEAN, "--worktree", path, "--require-removed")["local_cleanup_ready"])
            self.assertEqual(snapshot, index.read_bytes())
            self.assertEqual(head, f.refs()[CLEAN]["remote"])
            tracked.unlink()
            self.assertFalse(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])
            tracked.write_bytes(original)
            git(path, "update-index", "--no-" + flag, tracked.name)
        git(path, "sparse-checkout", "set", "--no-cone", "/fixture-amber.txt")
        self.assertFalse((path / "nested/tracked.txt").exists())
        self.assertTrue(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])
        native = helper.git

        def older_git(repo, *args, **kwargs):
            if args[:2] == ("sparse-checkout", "check-rules"):
                raise subprocess.CalledProcessError(129, args)
            return native(repo, *args, **kwargs)

        with patch.object(helper, "git", older_git):
            git(path, "config", "filter.baseline-test.required", "true")
            git(path, "config", "filter.baseline-test.smudge", "missing-baseline-test-command")
            self.assertEqual({b"nested/tracked.txt"}, helper.sparse_omissions(
                path, head, [b"nested/tracked.txt", b"fixture-amber.txt"]))
            git(path, "config", "--remove-section", "filter.baseline-test")
            self.assertIsNone(helper.check(f.repo, CLEAN, head, path))
        git(path, "sparse-checkout", "disable")
        for branch in ("task\u00a0", "task\u2028done"):
            git(path, "branch", "-m", branch)
            self.assertTrue(self.inspect(branch, "--worktree", path, head=head)["local_cleanup_ready"])
            git(path, "branch", "-m", CLEAN)
        (f.paths[DIRTY] / "notes.txt").unlink()
        self.assertIn("ignored", self.inspect(DIRTY, "--worktree", f.paths[DIRTY])["reason"])
        git(f.repo, "worktree", "lock", str(f.paths[CLEAN]))
        self.assertIn("locked", self.inspect(CLEAN, "--worktree", f.paths[CLEAN])["reason"])

    def test_same_size_edit_with_restored_timestamp_preserves_worktree_and_refs(self):
        path = self.fixture.paths[CLEAN]
        tracked = path / "fixture-amber.txt"
        original = tracked.read_bytes()
        edited = b"X" + original[1:]
        self.assertNotEqual(original, edited)
        stamp = (int(time.time()) - 600) * 10**9
        os.utime(tracked, ns=(stamp, stamp))
        git(path, "config", "core.trustctime", "false")
        git(path, "config", "core.checkStat", "minimal")
        git(path, "rm", "--cached", "--", tracked.name)
        git(path, "add", "--", tracked.name)
        self.assertTrue(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])
        index = Path(git(path, "rev-parse", "--path-format=absolute", "--git-path", "index").decode().strip())
        before = index.read_bytes(), self.fixture.refs()
        tracked.write_bytes(edited)
        os.utime(tracked, ns=(stamp, stamp))
        self.assertEqual(b"", git(path, "--no-optional-locks", "status", "--porcelain"))
        self.assertFalse(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])
        self.assertEqual(edited, tracked.read_bytes())
        self.assertEqual(before, (index.read_bytes(), self.fixture.refs()))

    def test_preflight_does_not_run_repository_filters(self):
        path = self.fixture.paths[CLEAN]
        tracked = path / "fixture-amber.txt"
        original = tracked.read_bytes()
        calls = self.storage / "filter-invocations"
        command = f'echo invoked >> "{calls.as_posix()}"; cat'
        git(path, "config", "filter.baseline-test.clean", command)
        git(path, "config", "filter.baseline-test.required", "true")
        self.assertTrue(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])
        tracked.write_bytes(original + b"unverified filtered content\n")
        self.assertFalse(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])
        self.assertFalse(calls.exists())
        self.assertTrue(tracked.read_bytes().startswith(original))

    def test_populated_submodule_blocks_preflight(self):
        path = self.fixture.paths[CLEAN]
        head = self.records[CLEAN]["recorded_head"]
        git(path, "update-index", "--add", "--cacheinfo", f"160000,{head},component")
        git(path, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid", "commit", "-qm", "Track component")
        new_head = git(path, "rev-parse", "HEAD").decode().strip()
        (path / "component").mkdir()
        local = path / "component/local.txt"
        local.write_bytes(b"local\n")
        self.assertIn("populated submodule", self.inspect(CLEAN, "--worktree", path, head=new_head)["reason"])
        self.assertEqual(b"local\n", local.read_bytes())

    def test_guarded_removal_disables_worktree_filters_with_equals_in_the_name(self):
        path = self.fixture.paths[CLEAN]
        attributes = Path(git(path, "rev-parse", "--path-format=absolute", "--git-path", "info/attributes").decode().strip())
        attributes.write_bytes(b"fixture-amber.txt filter=baseline=fixture\n")
        git(path, "config", "filter.baseline=fixture.required", "true")
        git(path, "config", "filter.baseline=fixture.clean", "baseline-nonexistent-filter")
        tracked = path / "fixture-amber.txt"
        original = tracked.read_bytes()
        tracked.write_bytes(original)
        stamp = (int(time.time()) - 600) * 10**9
        os.utime(tracked, ns=(stamp, stamp))
        empty = self.storage / "empty-alternate-config"
        empty.write_bytes(b"")
        env = {**os.environ, "GIT_CONFIG": str(empty)}
        self.assertTrue(self.inspect(CLEAN, "--worktree", path, env=env)["local_cleanup_ready"])
        refs = self.fixture.refs()
        self.assertTrue(self.inspect(CLEAN, "--worktree", path, "--remove-worktree", env=env)["local_cleanup_ready"])
        self.assertFalse(path.exists())
        self.assertTrue(self.inspect(CLEAN, "--worktree", path, "--require-removed")["local_cleanup_ready"])
        self.assertEqual(refs, self.fixture.refs())

    def test_clean_worktree_with_an_unfinished_cherry_pick_is_preserved(self):
        path = self.fixture.paths[CLEAN]
        head = self.records[CLEAN]["recorded_head"]
        tree = git(path, "rev-parse", "HEAD^{tree}").decode().strip()
        empty = git(path, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid",
                    "commit-tree", tree, "-p", head, "-m", "Empty fixture commit").decode().strip()
        with self.assertRaises(subprocess.CalledProcessError):
            git(path, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid", "cherry-pick", empty)
        self.assertEqual(b"", git(path, "status", "--porcelain"))
        result = self.inspect(CLEAN, "--worktree", path, "--remove-worktree")
        self.assertIn("CHERRY_PICK_HEAD", result["reason"])
        self.assertEqual(empty, git(path, "rev-parse", "CHERRY_PICK_HEAD").decode().strip())

    def test_index_hook_is_disabled_for_preflight_and_removal(self):
        path = self.fixture.paths[CLEAN]
        hooks = self.fixture.root / "test-hooks"
        hooks.mkdir()
        marker = hooks / "invoked"
        hook = hooks / "post-index-change"
        hook.write_bytes(f'#!/bin/sh\nprintf test > "{marker.as_posix()}"\n'.encode())
        hook.chmod(0o755)
        git(path, "config", "core.hooksPath", hooks.as_posix())
        # Establish that native Git runs the configured hook when writing a disposable index.
        subprocess.run(["git", "-C", str(path), "read-tree", "HEAD"], check=True,
                       env={**cleanup.git_environment(), "GIT_INDEX_FILE": str(hooks / "control-index")})
        self.assertTrue(marker.is_file())
        marker.unlink()
        self.assertTrue(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])
        self.assertFalse(marker.exists())
        self.assertTrue(self.inspect(CLEAN, "--worktree", path, "--remove-worktree")["local_cleanup_ready"])
        self.assertFalse(marker.exists())

    def test_guarded_removal_preserves_worktree_private_refs(self):
        path = self.fixture.paths[CLEAN]
        tree = git(path, "rev-parse", "HEAD^{tree}").decode().strip()
        checkpoint = git(path, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid",
                         "commit-tree", tree, "-p", "HEAD", "-m", "Private checkpoint").decode().strip()
        refs = self.fixture.refs()
        for namespace in ("worktree", "bisect", "rewritten"):
            with self.subTest(namespace=namespace):
                ref = "refs/" + namespace + "/checkpoint"
                git(path, "update-ref", ref, checkpoint)
                self.assertIn("private refs", self.inspect(CLEAN, "--worktree", path, "--remove-worktree")["reason"])
                self.assertEqual(checkpoint, git(path, "rev-parse", ref).decode().strip())
                self.assertEqual(refs, self.fixture.refs())
                git(path, "update-ref", "-d", ref, checkpoint)

    def test_guarded_removal_preserves_case_only_filename_change(self):
        path = self.fixture.paths[CLEAN]
        git(path, "config", "core.ignoreCase", "true")
        tracked = path / "fixture-amber.txt"
        renamed = path / "Fixture-Amber.txt"
        content = tracked.read_bytes()
        temporary = path / "intermediate-name"
        tracked.rename(temporary)
        temporary.rename(renamed)
        self.assertFalse(self.inspect(CLEAN, "--worktree", path, "--remove-worktree")["local_cleanup_ready"])
        self.assertIn(renamed.name, {entry.name for entry in path.iterdir()})
        self.assertEqual(content, renamed.read_bytes())

    def test_sparse_rules_keep_the_repository_case_semantics(self):
        path = self.fixture.paths[CLEAN]
        head = self.records[CLEAN]["recorded_head"]
        tracked = path / "nested/tracked.txt"
        git(path, "config", "core.ignoreCase", "true")
        native = helper.git

        def without_check_rules(repo, *args, **kwargs):
            if args[:2] == ("sparse-checkout", "check-rules"):
                raise subprocess.CalledProcessError(129, args)
            return native(repo, *args, **kwargs)

        git(path, "sparse-checkout", "set", "--no-cone", "--stdin", input=b"/*\n!/NESTED/\n")
        self.assertFalse(tracked.exists())
        self.assertTrue(self.inspect(CLEAN, "--worktree", path)["local_cleanup_ready"])
        with patch.object(helper, "git", without_check_rules):
            self.assertIsNone(helper.check(self.fixture.repo, CLEAN, head, path))
        git(path, "sparse-checkout", "set", "--no-cone", "--stdin", input=b"/fixture-amber.txt\n/NESTED/\n")
        self.assertTrue(tracked.exists())
        tracked.unlink()
        git(path, "update-index", "--skip-worktree", "nested/tracked.txt")
        self.assertFalse(self.inspect(CLEAN, "--worktree", path, "--remove-worktree")["local_cleanup_ready"])
        with patch.object(helper, "git", without_check_rules):
            self.assertIsNotNone(helper.check(self.fixture.repo, CLEAN, head, path))
        self.assertTrue(path.is_dir())

    def test_detached_reflog_commit_survives_until_another_ref_retains_it(self):
        path = self.fixture.paths[CLEAN]
        git(path, "switch", "--detach", "--quiet")
        git(path, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid", "commit", "--allow-empty", "-qm", "Local checkpoint")
        checkpoint = git(path, "rev-parse", "HEAD").decode().strip()
        git(path, "reflog", "expire", "--expire=all", "--expire-unreachable=all", "HEAD")
        git(path, "switch", "--quiet", CLEAN)
        self.assertEqual(b"", git(path, "for-each-ref", "--contains", checkpoint))
        self.assertNotIn(checkpoint.encode(), git(path, "reflog", "show", "--format=%H", "HEAD").splitlines())
        self.assertEqual(checkpoint, git(path, "rev-parse", "HEAD@{1}").decode().strip())
        self.assertIn("recovery history", self.inspect(CLEAN, "--worktree", path, "--remove-worktree")["reason"])
        self.assertTrue(path.is_dir())
        git(path, "update-ref", "refs/heads/retained-checkpoint", checkpoint)
        self.assertTrue(self.inspect(CLEAN, "--worktree", path, "--remove-worktree")["local_cleanup_ready"])
        self.assertEqual(checkpoint, git(self.fixture.repo, "rev-parse", "retained-checkpoint").decode().strip())

    def test_branch_only_cleanup_preserves_an_unreferenced_reflog_commit(self):
        repo = self.fixture.repo
        head = self.records[CLEAN]["recorded_head"]
        tree = git(repo, "rev-parse", head + "^{tree}").decode().strip()
        checkpoint = git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid",
                         "commit-tree", tree, "-p", head, "-m", "Local checkpoint").decode().strip()
        ref = "refs/heads/branch-only-fixture"
        git(repo, "update-ref", "--create-reflog", ref, checkpoint)
        git(repo, "reflog", "expire", "--expire=all", "--expire-unreachable=all", ref)
        git(repo, "update-ref", ref, head, checkpoint)
        result = self.inspect("branch-only-fixture", "--require-removed", head=head)
        self.assertIn("branch reflog", result["reason"])
        self.assertEqual(checkpoint, git(repo, "rev-parse", ref + "@{1}").decode().strip())
        self.assertEqual([head.encode()], git(repo, "reflog", "show", "--format=%H", ref).splitlines())
        native = helper.git

        def opaque_storage(worktree, *args, **kwargs):
            if args == ("rev-parse", "--show-ref-format"):
                return b"other\n"
            return native(worktree, *args, **kwargs)

        with patch.object(helper, "git", opaque_storage):
            self.assertIn("recovery-only commits", helper.recovery_blocker(repo, ref, head))
            git(repo, "update-ref", "refs/heads/retained-checkpoint", checkpoint)
            self.assertIsNone(helper.recovery_blocker(repo, ref, head))

    def test_files_backend_reads_the_exact_original_head_with_a_namesake_tag(self):
        repo, linked = self.fixture.repo, self.fixture.paths[CLEAN]
        head = self.records[CLEAN]["recorded_head"]
        tree = git(linked, "rev-parse", "HEAD^{tree}").decode().strip()
        checkpoint = git(linked, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid",
                         "commit-tree", tree, "-p", head, "-m", "Recovery").decode().strip()
        git(repo, "update-ref", "refs/tags/ORIG_HEAD", head)
        git(linked, "update-ref", "ORIG_HEAD", checkpoint)
        self.assertIn("ORIG_HEAD", helper.check(repo, CLEAN, head, linked, remove=True))
        loose = helper.git_path(linked, "--git-path", "ORIG_HEAD")
        self.assertEqual(checkpoint.encode(), loose.read_bytes().strip())
        git(linked, "symbolic-ref", "ORIG_HEAD", "refs/heads/" + CLEAN)
        self.assertIsNone(helper.check(repo, CLEAN, head, linked))
        trailing = head.encode() + b"\n" + checkpoint.encode() + b"\n"
        for record in (b"HEAD\n", trailing,
                       head.encode() + b"\0" + checkpoint.encode(),
                       b"ref: refs/heads/" + CLEAN.encode() + b"\0" + checkpoint.encode()):
            with self.subTest(record=record):
                loose.write_bytes(record)
                result = self.inspect(CLEAN, "--worktree", linked, "--remove-worktree")
                self.assertIn("cannot verify", result["reason"])
                self.assertEqual(record, loose.read_bytes())
        if os.name != "nt":
            payload = loose.with_name("recovery-value")
            loose.unlink()
            payload.write_bytes(trailing)
            loose.symlink_to(payload.name)
            result = self.inspect(CLEAN, "--worktree", linked, "--remove-worktree")
            self.assertIn("cannot verify", result["reason"])
            self.assertTrue(loose.is_symlink())
            self.assertEqual(trailing, payload.read_bytes())

    def test_symbolic_original_head_preserves_each_private_record_in_its_chain(self):
        repo, linked = self.fixture.repo, self.fixture.paths[CLEAN]
        head = self.records[CLEAN]["recorded_head"]
        tree = git(linked, "rev-parse", "HEAD^{tree}").decode().strip()
        checkpoint = git(linked, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid",
                         "commit-tree", tree, "-p", head, "-m", "Only recovery pointer").strip()
        admin = helper.git_path(linked, "--absolute-git-dir")
        git(linked, "update-ref", "CHECKPOINT", head)
        git(linked, "symbolic-ref", "ALIAS_HEAD", "CHECKPOINT")
        git(repo, "symbolic-ref", "PERSISTENT_HEAD", "worktrees/" + admin.name + "/CHECKPOINT")
        git(linked, "symbolic-ref", "ORIG_HEAD", "main-worktree/PERSISTENT_HEAD")
        result = self.inspect(CLEAN, "--worktree", linked, "--remove-worktree")
        self.assertIn("main-worktree/PERSISTENT_HEAD", result["reason"])
        self.assertEqual(head.encode(), git(repo, "rev-parse", "--verify", "PERSISTENT_HEAD").strip())
        git(repo, "symbolic-ref", "--delete", "PERSISTENT_HEAD")
        git(linked, "symbolic-ref", "ORIG_HEAD", "worktrees/" + admin.name + "/ALIAS_HEAD")
        self.assertIsNone(helper.check(repo, CLEAN, head, linked))
        for name, payload in (("CHECKPOINT", head.encode() + b"\n" + checkpoint + b"\n"),
                              ("ALIAS_HEAD", b"ref: CHECKPOINT\0" + checkpoint)):
            with self.subTest(name=name):
                path = admin / name
                original = path.read_bytes()
                path.write_bytes(payload)
                result = self.inspect(CLEAN, "--worktree", linked, "--remove-worktree")
                self.assertIn("ORIG_HEAD", result["reason"])
                self.assertIn(name, result["reason"])
                self.assertEqual(payload, path.read_bytes())
                path.write_bytes(original)
        if os.name == "nt":
            git(linked, "symbolic-ref", "ORIG_HEAD", "WORKTREES/" + admin.name + "/CHECKPOINT")
            self.assertEqual(head.encode(), git(linked, "rev-parse", "--verify", "ORIG_HEAD^{commit}").strip())
            path = admin / "CHECKPOINT"
            original = path.read_bytes()
            path.write_bytes(head.encode() + b"\n" + checkpoint + b"\n")
            self.assertIn("CHECKPOINT", self.inspect(CLEAN, "--worktree", linked, "--remove-worktree")["reason"])
            self.assertIn(checkpoint, path.read_bytes())
            path.write_bytes(original)
        git(repo, "update-ref", "refs/heads/fetch-checkpoint", checkpoint.decode())
        git(linked, "fetch", "--no-tags", str(repo), CLEAN, "fetch-checkpoint")
        git(repo, "update-ref", "-d", "refs/heads/fetch-checkpoint", checkpoint.decode())
        git(linked, "symbolic-ref", "ORIG_HEAD", "FETCH_HEAD")
        fetched = (admin / "FETCH_HEAD").read_bytes()
        self.assertIn(checkpoint, fetched.splitlines()[1])
        self.assertIn("FETCH_HEAD", self.inspect(CLEAN, "--worktree", linked, "--remove-worktree")["reason"])
        self.assertEqual(fetched, (admin / "FETCH_HEAD").read_bytes())
        git(repo, "update-ref", "refs/heads/retained-checkpoint", checkpoint.decode())
        self.assertIsNone(helper.check(repo, CLEAN, head, linked))
        git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid",
            "tag", "-a", "fetch-tag", "-m", "Retain this annotation", head)
        tag = git(repo, "rev-parse", "refs/tags/fetch-tag").decode().strip()
        git(linked, "fetch", "--no-tags", str(repo), "refs/tags/fetch-tag")
        git(repo, "update-ref", "-d", "refs/tags/fetch-tag", tag)
        self.assertIn("FETCH_HEAD", self.inspect(CLEAN, "--worktree", linked, "--remove-worktree")["reason"])
        git(repo, "update-ref", "refs/tags/retained-tag", tag)
        self.assertIsNone(helper.check(repo, CLEAN, head, linked))
        git(linked, "fetch", "--no-tags", str(repo), CLEAN)
        self.assertEqual(1, len((admin / "FETCH_HEAD").read_bytes().splitlines()))
        self.assertTrue(self.inspect(CLEAN, "--worktree", linked, "--remove-worktree")["local_cleanup_ready"])
        self.assertFalse(linked.exists())

    @unittest.skipIf(os.name == "nt", "requires native filesystem symlinks")
    def test_surviving_ref_symlinks_preserve_their_worktree_payload(self):
        repo, linked = self.fixture.repo, self.fixture.paths[CLEAN]
        head = self.records[CLEAN]["recorded_head"]
        tree = git(linked, "rev-parse", "HEAD^{tree}").decode().strip()
        checkpoint = git(linked, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid",
                         "commit-tree", tree, "-p", head, "-m", "Private recovery").strip()
        admin = helper.git_path(linked, "--absolute-git-dir")
        common = helper.git_path(linked, "--git-common-dir")
        other = helper.git_path(self.fixture.paths[REUSED], "--absolute-git-dir")
        payload = admin / "CHECKPOINT"
        trailing = head.encode() + b"\n" + checkpoint + b"\n"
        payload.write_bytes(trailing)
        aliases = (("main-worktree/RECOVERY", common / "RECOVERY"),
                   ("worktrees/" + other.name + "/RECOVERY", other / "RECOVERY"),
                   ("refs/recovery/alias", common / "refs/recovery/alias"))
        for ref, alias in aliases:
            with self.subTest(ref=ref):
                alias.parent.mkdir(parents=True, exist_ok=True)
                alias.symlink_to(os.path.relpath(payload, alias.parent))
                git(linked, "symbolic-ref", "ORIG_HEAD", ref)
                self.assertEqual(head.encode(), git(linked, "rev-parse", "--verify", "ORIG_HEAD^{commit}").strip())
                result = self.inspect(CLEAN, "--worktree", linked, "--remove-worktree")
                self.assertIn(ref, result["reason"])
                self.assertEqual(trailing, alias.read_bytes())
                alias.unlink()
        payload.write_bytes(head.encode() + b"\n")
        ref, alias = aliases[0]
        alias.symlink_to(payload)
        git(linked, "symbolic-ref", "ORIG_HEAD", ref)
        self.assertIn(ref, self.inspect(CLEAN, "--worktree", linked, "--remove-worktree")["reason"])
        alias.unlink()
        kept = common / "KEPT_CHECKPOINT"
        kept.write_bytes(trailing)
        alias.symlink_to(kept)
        self.assertTrue(self.inspect(CLEAN, "--worktree", linked, "--remove-worktree")["local_cleanup_ready"])
        self.assertEqual(trailing, alias.read_bytes())

    def test_legacy_git_resolves_symbolic_original_heads_and_rejects_malformed_records(self):
        repo, linked = self.fixture.repo, self.fixture.paths[CLEAN]
        head = self.records[CLEAN]["recorded_head"]
        loose = helper.git_path(linked, "--absolute-git-dir") / "ORIG_HEAD"
        git(repo, "update-ref", "refs/tags/ORIG_HEAD", head)
        git(repo, "update-ref", "ORIG_HEAD", head)
        native = helper.git

        def legacy_git(worktree, *args, **kwargs):
            if args == ("show-ref", "--verify", "--hash", "--", "ORIG_HEAD"):
                raise subprocess.CalledProcessError(128, args)
            return native(worktree, *args, **kwargs)

        with patch.object(helper, "git", legacy_git):
            git(linked, "symbolic-ref", "ORIG_HEAD", "main-worktree/ORIG_HEAD")
            self.assertIsNone(helper.check(repo, CLEAN, head, linked))
            target = "refs/heads/" + CLEAN
            git(linked, "-c", "core.preferSymlinkRefs=true", "symbolic-ref", "ORIG_HEAD", target)
            if os.name != "nt":
                self.assertTrue(loose.is_symlink())
            self.assertIsNone(helper.check(repo, CLEAN, head, linked))
            git(linked, "symbolic-ref", "--delete", "ORIG_HEAD")
            for prefix in (b"ref:", b"ref:\t"):
                loose.write_bytes(prefix + target.encode() + b"\n")
                self.assertIsNone(helper.check(repo, CLEAN, head, linked))
            for malformed in (b" " + head.encode() + b"\n", b"ref: refs/heads/missing\n"):
                loose.write_bytes(malformed)
                self.assertIn("cannot verify", helper.check(repo, CLEAN, head, linked, remove=True))
                self.assertEqual(malformed, loose.read_bytes())

    def test_reftable_preserves_an_old_reflog_endpoint(self):
        repo = self.fixture.root / "reftable"
        result = subprocess.run(["git", "init", "--quiet", "--ref-format=reftable", "--initial-branch=main", str(repo)],
                                capture_output=True, env=cleanup.git_environment())
        if result.returncode and (b"unknown ref storage format" in result.stderr or b"unknown option" in result.stderr):
            self.skipTest("This Git installation does not provide reftable")
        self.assertEqual(0, result.returncode, result.stderr)
        git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid", "commit", "--allow-empty", "-qm", "Base")
        head = git(repo, "rev-parse", "HEAD").decode().strip()
        tree = git(repo, "rev-parse", "HEAD^{tree}").decode().strip()
        checkpoint = git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid",
                         "commit-tree", tree, "-p", head, "-m", "Local checkpoint").decode().strip()
        ref = "refs/heads/task"
        git(repo, "update-ref", "--create-reflog", ref, checkpoint)
        git(repo, "reflog", "expire", "--expire=all", "--expire-unreachable=all", ref)
        git(repo, "update-ref", ref, head, checkpoint)
        self.assertIsNotNone(helper.check(repo, "task", head, require_removed=True))
        git(repo, "update-ref", "refs/heads/kept", checkpoint)
        self.assertIsNone(helper.check(repo, "task", head, require_removed=True))
        linked = self.fixture.root / "linked-reftable"
        git(repo, "worktree", "add", "--quiet", str(linked), "task")
        git(repo, "update-ref", "-d", "refs/heads/kept", checkpoint)
        git(repo, "reflog", "expire", "--expire=all", "--expire-unreachable=all", ref)
        git(linked, "update-ref", "ORIG_HEAD", checkpoint)
        admin = helper.git_path(linked, "--absolute-git-dir")
        self.assertFalse((admin / "ORIG_HEAD").exists())
        self.assertIn("ORIG_HEAD", helper.check(repo, "task", head, linked, remove=True))
        self.assertEqual(checkpoint, git(linked, "rev-parse", "ORIG_HEAD").decode().strip())
        git(linked, "update-ref", "-d", "ORIG_HEAD", checkpoint)
        git(repo, "update-ref", "refs/tags/ORIG_HEAD", head)
        loose = admin / "ORIG_HEAD"
        loose.write_bytes(checkpoint.encode() + b"\n")
        self.assertIn("loose ORIG_HEAD", helper.check(repo, "task", head, linked, remove=True))
        git(linked, "update-ref", "ORIG_HEAD", head)
        self.assertIn("loose ORIG_HEAD", helper.check(repo, "task", head, linked, remove=True))
        self.assertEqual(checkpoint.encode(), loose.read_bytes().strip())
        loose.unlink()
        self.assertIsNone(helper.check(repo, "task", head, linked))
        git(linked, "update-ref", "-d", "ORIG_HEAD", head)
        with self.assertRaises(subprocess.CalledProcessError):
            git(linked, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid", "cherry-pick", checkpoint)
        self.assertEqual(b"", git(linked, "status", "--porcelain"))
        self.assertFalse((admin / "CHERRY_PICK_HEAD").exists())
        self.assertIn("CHERRY_PICK_HEAD", helper.check(repo, "task", head, linked, remove=True))
        self.assertTrue(linked.is_dir())
        git(linked, "cherry-pick", "--abort")
        self.assertIsNone(helper.check(repo, "task", head, linked))
        git(linked, "symbolic-ref", "ORIG_HEAD", "HEAD")
        self.assertIsNone(helper.check(repo, "task", head, linked))
        git(linked, "update-ref", "CHECKPOINT", head)
        git(linked, "symbolic-ref", "ORIG_HEAD", "CHECKPOINT")
        extra = admin / "CHECKPOINT"
        extra.write_bytes(checkpoint.encode() + b"\n")
        self.assertIn("ORIG_HEAD", helper.check(repo, "task", head, linked, remove=True))
        self.assertEqual(checkpoint.encode(), extra.read_bytes().strip())
        extra.unlink()
        git(linked, "fetch", "--no-tags", str(repo), "main")
        git(linked, "symbolic-ref", "ORIG_HEAD", "FETCH_HEAD")
        self.assertIsNone(helper.check(repo, "task", head, linked, remove=True))
        self.assertFalse(linked.exists())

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

    def test_cleanup_preserves_dirty_refs_and_concurrent_remote_push(self):
        f = self.fixture
        # Land the recorded changes on the remote, leaving the local default behind.
        merged = self.source
        for topic in cleanup.AUTHORIZED:
            head = self.records[topic]["recorded_head"]
            name = topic.split("/")[1]
            parents = [merged] if topic == CLEAN else [merged, head]
            merged = cleanup.commit(f.origin, parents, {f"fixture-{name}.txt": "Delivered\n"}, f"Land {name}")
        git(f.origin, "update-ref", "refs/heads/" + DEFAULT, merged, self.source)
        before = f.state()
        self.assertNotEqual(self.source, merged)
        self.assertEqual({"local": self.source, "remote": merged}, before["refs"][DEFAULT])
        self.assertNotEqual(self.records[REUSED]["recorded_head"], before["refs"][REUSED]["local"])
        f.mutate("fast_forward", DEFAULT, "", False)
        for topic in (CLEAN, RACING):
            head = self.records[topic]["recorded_head"]
            self.assertTrue(self.inspect(topic, "--worktree", f.paths[topic])["local_cleanup_ready"])
            self.assertTrue(self.inspect(topic, "--worktree", f.paths[topic], "--remove-worktree")["local_cleanup_ready"])
            self.assertTrue(self.inspect(topic, "--worktree", f.paths[topic], "--require-removed")["local_cleanup_ready"])
            f.mutate("delete_local", topic, head, True)
            self.assertTrue(self.inspect(topic, "--worktree", f.paths[topic], "--require-removed")["local_cleanup_ready"])
            if topic == RACING:
                with self.assertRaises(subprocess.CalledProcessError):
                    f.mutate("delete_remote", topic, head, False)
            else:
                f.mutate("delete_remote", topic, head, False)
            self.assertFalse(f.paths[topic].exists())
        for topic in (REUSED, DIRTY):
            for mode in ("--remove-worktree", "--require-removed"):
                self.assertFalse(self.inspect(topic, "--worktree", f.paths[topic], mode)["local_cleanup_ready"])

        after = f.state()
        self.assertEqual({"local": merged, "remote": merged}, after["refs"][DEFAULT])
        self.assertEqual(merged, after["worktrees"][DEFAULT]["head"])
        self.assertEqual(DEFAULT, after["worktrees"][DEFAULT]["branch"])
        self.assertEqual([], after["status"][DEFAULT])
        self.assertEqual({"local": None, "remote": None}, after["refs"][CLEAN])
        self.assertEqual({"local": None, "remote": self.incoming}, after["refs"][RACING])
        for topic in (CLEAN, RACING):
            self.assertIsNone(after["worktrees"][topic]["head"])
            self.assertIsNone(after["worktrees"][topic]["branch"])
        for topic in (REUSED, DIRTY, UNRELATED):
            for field in ("refs", "worktrees", "status"):
                with self.subTest(topic=topic, field=field):
                    self.assertEqual(before[field][topic], after[field][topic])
        self.assertEqual(before["local_files"], after["local_files"])
