import json
from pathlib import Path
import unittest

import support
from cli_events import finish, parse_lines, summarize
from codex_permissions import claude_args, codex_args, cursor_args

CODEX = [
    '{"type":"thread.started","thread_id":"t-1"}',
    '{"type":"item.completed","item":{"type":"agent_message","text":"Done."}}',
    '{"type":"turn.completed","usage":{}}',
]
CLAUDE = [
    '{"type":"system","subtype":"init","session_id":"s-1"}',
    '{"type":"result","subtype":"success","is_error":false,"result":"Report","session_id":"s-1",'
    '"stop_reason":"end_turn","permission_denials":[]}',
]


class EventTests(unittest.TestCase):
    def test_codex_stream(self):
        summary = summarize(parse_lines(CODEX))
        self.assertEqual(("t-1", "completed", "Done."),
                         (summary.session_id, summary.status, summary.final_message))

    def test_claude_stream(self):
        summary = summarize(parse_lines(CLAUDE))
        self.assertEqual(("s-1", "completed", "Report"),
                         (summary.session_id, summary.status, summary.final_message))

    def test_failures(self):
        failed = summarize(parse_lines(['{"type":"turn.failed","error":{"message":"quota"}}']))
        self.assertEqual(("failed", ["quota"]), (failed.status, failed.errors))
        claude = summarize([{"type": "result", "subtype": "error_max_turns", "is_error": True}])
        self.assertEqual("failed", claude.status)

    def test_pre_init_claude_hook_must_match_session(self):
        for session, expected in (("s-1", "completed"), ("other", "failed")):
            events = [{"type": "system", "subtype": "hook_started", "session_id": session}, *parse_lines(CLAUDE)]
            self.assertEqual(expected, finish(summarize(events, client="claude"), 0).status)

    def test_claude_incomplete_and_denied_results_fail(self):
        init, result = parse_lines(CLAUDE)
        for fields in ({"stop_reason": "max_tokens"}, {"stop_reason": "refusal"}, {"stop_reason": None},
                       {"terminal_reason": "aborted_streaming"}, {"permission_denials": [{"tool_name": "Edit"}]}):
            with self.subTest(fields=fields):
                self.assertEqual("failed", summarize([init, result | fields], client="claude").status)
        refused = {"type": "system", "subtype": "model_refusal_fallback"}
        self.assertEqual("failed", summarize([init, refused, result], client="claude").status)
        del result["permission_denials"]
        self.assertEqual("failed", summarize([init, result], client="claude").status)

    def test_inspection_binds_protocol_without_client_argument(self):
        thread, message, done = parse_lines(CODEX)
        init, result = parse_lines(CLAUDE)
        for events in ([thread, dict(result, session_id="t-1")], [init, message, done]):
            self.assertEqual("failed", summarize(events).status)

    def test_malformed_completed_item_cannot_reuse_an_earlier_message(self):
        thread, message, done = parse_lines(CODEX)
        for item in (None, 5, {}, {"type": ""}, {"type": "agent_message", "text": None}):
            events = [thread, message, {"type": "item.completed", "item": item}, done]
            self.assertEqual("failed", finish(summarize(events), 0).status)

    def test_noise_is_ignored(self):
        self.assertEqual([{"a": 1}], list(parse_lines(["", "warning: x", "[1]", json.dumps({"a": 1})])))

    def test_finish_settles_exit(self):
        self.assertEqual("failed", finish(summarize(parse_lines(CODEX)), 2).status)
        self.assertEqual("failed", finish(summarize([]), 0).status)
        silent = summarize(parse_lines(CODEX[:2]))
        self.assertEqual("failed", finish(silent, 0).status)

    def test_malformed_final_event_cannot_certify_stale_progress(self):
        lines = [*CODEX[:2], '{"type":"item.completed","item":', CODEX[2]]
        summary = finish(summarize(parse_lines(lines), client="codex"), 0)
        self.assertEqual("failed", summary.status)
        self.assertIn("malformed worker event", summary.errors)
        self.assertIsNone(summary.final_message)

    def test_rejects_protocol_mismatch_and_invalid_turn_sequences(self):
        for client, stream in (("claude", CODEX), ("codex", CLAUDE),
                               ("codex", CODEX + ['{"type":"turn.started"}']),
                               ("claude", CLAUDE + CLAUDE[1:]),
                               ("codex", CODEX[:2] + ['{"type":"error","message":"lost"}', CODEX[2]]),
                               ("claude", [CLAUDE[0], CLAUDE[1].replace("s-1", "other")])):
            with self.subTest(client=client, stream=stream):
                summary = finish(summarize(parse_lines(stream), client=client), 0)
                self.assertEqual("failed", summary.status)
                self.assertIsNone(summary.final_message)

    def test_no_false_completion(self):
        for events in (CODEX[1:], CODEX[::2], CODEX[:1] + CLAUDE,
                       ['{"type":"turn.failed"}', *CODEX],
                       [CODEX[0], CODEX[1].replace('"text"', '"phase":"commentary","text"'), CODEX[2]]):
            self.assertEqual("failed", finish(summarize(parse_lines(events)), 0).status)


    def test_later_work_cannot_certify_stale_progress(self):
        thread, message, done = parse_lines(CODEX)
        progress = {"type": "item.completed", "item": {"type": "agent_message", "text": "progress"}}
        for item in ({"type": "command_execution", "command": "ls"},
                     {"type": "error", "message": "tool failed"},
                     {"type": "reasoning", "text": "still working"}):
            events = [thread, progress, {"type": "item.completed", "item": item}, done]
            summary = finish(summarize(events, client="codex"), 0)
            self.assertEqual("failed", summary.status)
            self.assertIsNone(summary.final_message)

    def test_unfinished_stream_withholds_final_message(self):
        thread, message, _done = parse_lines(CODEX)
        summary = summarize([thread, message], client="codex")
        self.assertEqual(("running", None, "Done."),
                         (summary.status, summary.final_message, summary.candidate_message))

    def test_claude_inspection_requires_terminal_fields(self):
        init, result = parse_lines(CLAUDE)
        del result["stop_reason"]
        del result["permission_denials"]
        self.assertEqual("failed", summarize([init, result]).status)
        self.assertEqual("failed", summarize([init, result], client="claude").status)

    def test_cli_requires_client(self):
        import contextlib
        import io
        import tempfile
        from cli_events import main
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "events.jsonl"
            path.write_text("\n".join(CLAUDE) + "\n", encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main([str(path)])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(0, main([str(path), "--client", "claude"]))
            self.assertEqual("completed", json.loads(out.getvalue())["status"])


class PermissionTests(unittest.TestCase):
    def test_mapping(self):
        self.assertEqual(["--sandbox", "read-only"], codex_args("read-only", "read-only"))
        self.assertEqual(["--approve-for-me"], codex_args("workspace-write", "workspace-write"))
        for level in ("read-only", "workspace-write"):
            self.assertEqual(["--permission-mode", "auto"], claude_args(level, level))
        self.assertEqual(["--mode=ask"], cursor_args("read-only", "read-only"))
        with self.assertRaises(ValueError):
            cursor_args("workspace-write", "workspace-write")

    def test_only_matching_known_levels(self):
        for build in (codex_args, claude_args, cursor_args):
            with self.assertRaises(ValueError):
                build("workspace-write", "read-only")
            with self.assertRaises(ValueError):
                build("read-only", "workspace-write")
            with self.assertRaises(ValueError):
                build("danger-full-access", "danger-full-access")


if __name__ == "__main__":
    unittest.main()
