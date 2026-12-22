import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from support import fake_worker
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
                                   "--parent-level", "workspace-write"])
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
                          "--permission-mode", "plan", "--model", "opus", "--effort", "high", "--resume", "s-4"],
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
                                   "--parent-level", "read-only", "--resume", session])
        self.assertEqual(0, code)
        call = json.loads((self.folder / "call.json").read_text())
        self.assertEqual(expected + ["--resume", "cursor-1"], call["argv"])
        self.assertEqual("Follow up.", call["stdin"])

    def test_cursor_invalid_launch_rejected_before_dispatch(self):
        for options in ([], ["--model", "auto"], ["--model", "default"], ["--model", "x", "--effort", "high"],
                        ["--model", "x", "--level", "workspace-write"]):
            with self.subTest(options=options), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.run_mixed("cursor", *options)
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
