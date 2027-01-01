import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

from support import fake_worker, verified_settings
import codex_listener

EVENTS = [
    '{"type":"thread.started","thread_id":"t-9"}',
    '{"type":"item.completed","item":{"type":"agent_message","text":"Factual report."}}',
    '{"type":"turn.completed"}',
]


class ListenerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.inbox = self.folder / "inbox"
        self.inbox.mkdir()
        (self.inbox / "job1.brief.md").write_text("Inspect the config.", encoding="utf-8")

    def run_listener(self, worker, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = codex_listener.main([
                "job1", "--inbox", str(self.inbox), "--cwd", str(self.folder),
                *verified_settings("workspace-write", "fast"), "--codex", str(worker), *extra,
            ])
        return code, out.getvalue().strip().splitlines()[-1]

    def call(self):
        return json.loads((self.folder / "call.json").read_text(encoding="utf-8"))

    def test_completed_job_writes_report_and_resume_line(self):
        code, line = self.run_listener(fake_worker(self.folder, EVENTS),
                                       "--model", "gpt-x", "--effort", "high")
        report = self.inbox / "job1.report.md"
        self.assertEqual(0, code)
        self.assertEqual(f"RESUME job1 status=completed session=t-9 report={report}", line)
        self.assertEqual("Factual report.\n", report.read_text(encoding="utf-8"))
        self.assertEqual("completed",
                         json.loads((self.inbox / "job1.status.json").read_text())["status"])
        self.assertEqual(3, len((self.inbox / "job1.events.jsonl").read_text().splitlines()))
        call = self.call()
        self.assertEqual("Inspect the config.", call["stdin"])
        self.assertEqual(["exec", "--json", "--cd", str(self.folder), "--approve-for-me",
                          "--model", "gpt-x", "-c", "model_reasoning_effort=high", "-"],
                         call["argv"])

    def test_resume_targets_session(self):
        self.run_listener(fake_worker(self.folder, EVENTS), "--resume", "t-9")
        self.assertIn("--approve-for-me", self.call()["argv"])
        self.assertEqual(["resume", "t-9", "-"], self.call()["argv"][-3:])

    def test_no_launch_without_each_verified_setting(self):
        worker = fake_worker(self.folder, EVENTS)
        settings = verified_settings("workspace-write", "fast")
        for index in range(0, len(settings), 2):
            with self.subTest(missing=settings[index]), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    codex_listener.main(["job1", "--inbox", str(self.inbox), "--codex", str(worker),
                                         *settings[:index], *settings[index + 2:]])
        self.assertFalse((self.folder / "call.json").exists())
        self.assertFalse((self.inbox / "job1.events.jsonl").exists())

    def test_redirected_receipt_is_utf8(self):
        report = self.inbox / "共有" / "job1.report.md"
        raw = io.BytesIO()
        with io.TextIOWrapper(raw, encoding="ascii") as stream, contextlib.redirect_stdout(stream):
            codex_listener.emit_receipt("job1", codex_listener.Summary(status="completed", session_id="t-9"), report)
            self.assertIn(str(report), raw.getvalue().decode("utf-8"))

    def test_invalid_utf8_retains_raw_evidence_but_fails_receipt(self):
        paths = codex_listener.job_paths(self.inbox, "job1")
        stream = "\n".join(EVENTS).encode().replace(b"Factual", b"\xff")
        command = [sys.executable, "-c", f"import sys; sys.stdout.buffer.write({stream!r})"]
        result = codex_listener.run_job(command, paths, self.folder)
        self.assertEqual(stream, paths["events"].read_bytes())
        self.assertEqual("failed", result.status)
        self.assertIn("invalid UTF-8", paths["report"].read_text(encoding="utf-8"))

    def test_concurrent_report_is_not_overwritten_or_certified(self):
        paths = codex_listener.job_paths(self.inbox, "job1")
        command = [sys.executable, "-c",
                   "from pathlib import Path; Path('inbox/job1.report.md').write_text('other'); "
                   f"print({chr(10).join(EVENTS)!r})"]
        result = codex_listener.run_job(command, paths, self.folder)
        self.assertEqual("failed", result.status)
        self.assertEqual("other", paths["report"].read_text())
        self.assertEqual("failed", json.loads(paths["status"].read_text())["status"])

    def test_reject_duplicate_or_escaped_jobs(self):
        worker = fake_worker(self.folder, EVENTS)
        self.run_listener(worker)
        with self.assertRaises(FileExistsError):
            self.run_listener(worker)
        for job in ("../escape", r"..\escape", "x:y", "a\nb"):
            with self.assertRaises(ValueError):
                codex_listener.job_paths(self.inbox, job)

    def test_missing_executable_reports_failure(self):
        code, line = self.run_listener(self.folder / "missing-worker")
        self.assertEqual(1, code)
        self.assertIn("status=failed", line)

    def test_failed_worker(self):
        code, line = self.run_listener(fake_worker(self.folder, EVENTS[:1], exit_code=3))
        self.assertEqual(1, code)
        self.assertIn("status=failed", line)
        self.assertIn("exit code 3", (self.inbox / "job1.report.md").read_text())

    def test_broader_level_is_refused_before_launch(self):
        with self.assertRaises(ValueError):
            codex_listener.codex_command("codex", self.folder, None, None,
                                         "workspace-write", "read-only", None)


if __name__ == "__main__":
    unittest.main()
