import contextlib
import io
import json
import tempfile
import unittest
from itertools import product
from pathlib import Path

from support import fake_worker, verified_settings
import mixed_cli
from cli_events import finish, summarize

CLAUDE = [
    '{"type":"system","subtype":"init","session_id":"s-4"}',
    '{"type":"result","subtype":"success","is_error":false,"result":"Claude report","session_id":"s-4",'
    '"stop_reason":"end_turn","permission_denials":[]}',
]
CURSOR_INIT = {"type": "system", "subtype": "init", "session_id": "cursor-1"}
CURSOR_RESULT = {"type": "result", "subtype": "success", "is_error": False,
                 "session_id": "cursor-1", "result": "Cursor report"}


class MixedTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / "w.brief.md").write_text("Review the diff.", encoding="utf-8")

    def run_mixed(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = mixed_cli.main([*args, "w", "--inbox", str(self.folder), "--cwd", str(self.folder),
                                   *verified_settings("read-only", "standard")])
        return code, out.getvalue().strip().splitlines()[-1]

    def test_claude_worker(self):
        worker = fake_worker(self.folder, CLAUDE)
        code, line = self.run_mixed("claude", "--executable", str(worker), "--model", "opus",
                                    "--effort", "high", "--resume", "s-4")
        self.assertEqual(0, code)
        self.assertIn("status=completed session=s-4", line)
        self.assertEqual("Claude report\n", (self.folder / "w.report.md").read_text())
        call = json.loads((self.folder / "call.json").read_text())
        self.assertEqual("Review the diff.", call["stdin"])
        self.assertEqual(["-p", "--output-format", "stream-json", "--verbose",
                          "--permission-mode", "auto", "--model", "opus", "--effort", "high", "--resume", "s-4"],
                         call["argv"])

    def test_codex_worker(self):
        worker = fake_worker(self.folder, [
            '{"type":"thread.started","thread_id":"t-2"}',
            '{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}',
            '{"type":"turn.completed"}',
        ])
        code, line = self.run_mixed("codex", "--executable", str(worker), "--effort", "low")
        self.assertEqual(0, code)
        self.assertIn("session=t-2", line)
        call = json.loads((self.folder / "call.json").read_text())
        self.assertEqual(["exec", "--json", "--cd", str(self.folder), "--sandbox", "read-only",
                          "-c", "model_reasoning_effort=low", "-"], call["argv"])

    def test_claude_wrong_resume(self):
        worker = fake_worker(self.folder, CLAUDE)
        code, line = self.run_mixed("claude", "--executable", str(worker), "--resume", "s-5")
        self.assertEqual(1, code)
        self.assertIn("status=failed", line)

    def test_cursor_launch_and_resume(self):
        worker = fake_worker(self.folder, [json.dumps(CURSOR_INIT),
                                          '{"type":"assistant","message":{"content":[]}}',
                                          json.dumps(CURSOR_RESULT)])
        args = ["cursor", "--executable", str(worker), "--model", "example-high"]
        code, line = self.run_mixed(*args)
        self.assertEqual(0, code)
        self.assertIn("status=completed session=cursor-1", line)
        self.assertEqual("Cursor report\n", (self.folder / "w.report.md").read_text())
        call = json.loads((self.folder / "call.json").read_text())
        self.assertEqual("Review the diff.", call["stdin"])
        expected = ["--print", "--mode=ask", "--output-format", "stream-json", "--model", "example-high"]
        self.assertEqual(expected, call["argv"])
        session = json.loads((self.folder / "w.status.json").read_text())["session_id"]
        (self.folder / "next.brief.md").write_text("Follow up.", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            code = mixed_cli.main([*args, "next", "--inbox", str(self.folder), "--cwd", str(self.folder),
                                   *verified_settings("read-only", "standard"), "--resume", session])
        self.assertEqual(0, code)
        call = json.loads((self.folder / "call.json").read_text())
        self.assertEqual(expected + ["--resume", "cursor-1"], call["argv"])
        self.assertEqual("Follow up.", call["stdin"])

    def test_cursor_invalid_launch_rejected_before_dispatch(self):
        worker = fake_worker(self.folder, [])
        for options in ([], ["--model", "auto"], ["--model", "default"], ["--model", "x", "--effort", "high"],
                        ["--model", "x", "--level", "workspace-write"], ["--model", "x", "--parent-speed", "fast"]):
            with self.subTest(options=options), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.run_mixed("cursor", "--executable", str(worker), *options)
        self.assertFalse((self.folder / "w.events.jsonl").exists())

    def test_invalid_settings_block_launch_and_resume(self):
        worker = fake_worker(self.folder, CLAUDE)
        invalid = (("--parent-approval", "manual"), ("--verified-worker-approval", "manual"),
                   ("--parent-speed", "unknown"), ("--verified-worker-speed", "fast"),
                   ("--level", "workspace-write"), ("--parent-level", "workspace-write"))
        for client, resume, (flag, value) in product(("codex", "claude", "cursor"), ([], ["--resume", "s-4"]), invalid):
            settings = verified_settings("read-only", "standard")
            settings[settings.index(flag) + 1] = value
            with self.subTest(client=client, resume=resume, flag=flag), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    mixed_cli.main([client, "w", "--inbox", str(self.folder), "--model", "example-high",
                                    "--executable", str(worker), *settings, *resume])
        self.assertFalse((self.folder / "call.json").exists())
        self.assertFalse((self.folder / "w.events.jsonl").exists())

    def test_cursor_invalid_receipts_never_complete(self):
        for events in ([CURSOR_RESULT], [CURSOR_INIT], [CURSOR_INIT, CURSOR_RESULT, CURSOR_RESULT],
                       [CURSOR_INIT, dict(CURSOR_RESULT, session_id="other")],
                       [CURSOR_INIT, dict(CURSOR_RESULT, is_error=True)],
                       [CURSOR_INIT, dict(CURSOR_RESULT, is_error=None)],
                       [CURSOR_INIT, {"type": "error", "message": "failed"}, CURSOR_RESULT]):
            with self.subTest(events=events):
                self.assertEqual("failed", finish(summarize(events, client="cursor"), 0).status)


if __name__ == "__main__":
    unittest.main()
