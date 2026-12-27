import io
import json
import re
import shlex
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Record
from unittest.mock import AsyncMock, Mock, call, patch


SKILL = Path(__file__).resolve().parents[1] / "skills" / "mcp-builder"
SCRIPTS = SKILL / "scripts"
EXAMPLE = SCRIPTS / "example_evaluation.xml"

with patch.object(sys, "path", [str(SCRIPTS), *sys.path]), patch.dict(sys.modules):
    import connections
    import evaluation


def tool(name, **hints):
    return Record(
        name=name, description=name, inputSchema={"type": "object"},
        annotations=Record(**hints) if hints else None,
    )


def connection_with(*tools):
    connection = connections.create_connection("stdio", command="unused")
    connection.session = AsyncMock()
    connection.session.list_tools.return_value = Record(tools=tools)
    return connection


def request(identifier, name):
    return Record(type="tool_use", id=identifier, name=name, input={"id": identifier})


def text(value):
    return Record(type="text", text=value)


class CommandTests(unittest.TestCase):
    def test_requires_model_and_explicit_exact_names(self):
        approval = ["--read-only-tool", "lookup"]
        model = ["--model", "selected"]
        for options in (approval, model, ["-m", " ", *approval],
                        *([*model, "--read-only-tool", name] for name in ("", "*", "get*", "a,b", " a"))):
            with self.subTest(options=options), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as exit_info:
                    evaluation.parse_args(["eval.xml", *options])
                self.assertEqual(exit_info.exception.code, 2)

    def test_documented_commands_parse_for_each_transport(self):
        guide = (SKILL / "reference" / "evaluation.md").read_text(encoding="utf-8")
        help_text = io.StringIO()
        with redirect_stdout(help_text), self.assertRaises(SystemExit):
            evaluation.parse_args(["--help"])
        for source in (guide, help_text.getvalue()):
            commands = re.findall(r"^ *python (?:scripts/)?evaluation\.py (.+)$",
                                  source.replace("\\\n", ""), re.MULTILINE)
            transports = set()
            for command in commands:
                if command == "--help":
                    continue
                args = evaluation.parse_args(shlex.split(command))
                self.assertEqual(args.model, "$MODEL")
                self.assertIn("search", args.read_only_tools)
                self.assertEqual(args.eval_file.suffix, ".xml")
                connection = connections.create_connection(
                    args.transport, command=args.command, args=args.args, url=args.url,
                )
                if args.transport == "stdio":
                    self.assertEqual(connection.args, ["my_server.py"])
                else:
                    self.assertTrue(connection.url.startswith("http://localhost:"))
                transports.add(args.transport)
            self.assertEqual(transports, {"stdio", "http", "sse"})


class EvaluationTests(unittest.IsolatedAsyncioTestCase):
    async def test_discovery_and_dispatch_require_exact_approval_and_no_conflict(self):
        connection = connection_with(
            tool("lookup"), tool("Lookup", readOnlyHint=True), tool("write", readOnlyHint=False),
            tool("remove", readOnlyHint=True, destructiveHint=True), tool("duplicate"), tool("duplicate"),
        )
        with self.assertRaises(PermissionError):
            await connection.call_tool("lookup", {})
        approved = frozenset({"lookup", "write", "remove", "duplicate", "missing"})
        tools = await connection.list_tools(approved)
        self.assertEqual(tools, [{"name": "lookup", "description": "lookup", "input_schema": {
            "type": "object", "properties": {}, "required": [], "additionalProperties": False}}])
        with self.assertRaises(PermissionError):
            await connection.call_tool("lookup", {"unexpected": True})
        for name in ("Lookup", "write", "remove", "duplicate", "missing", "look"):
            with self.subTest(name=name), self.assertRaises(PermissionError):
                await connection.call_tool(name, {})
        with self.assertRaises(ValueError):
            await connection.list_tools(frozenset())
        with self.assertRaises(PermissionError):
            await connection.call_tool("lookup", {})
        connection.session.call_tool.assert_not_awaited()

    async def test_invalid_questions_stop_before_discovery_or_model_initialization(self):
        pair = "<qa_pair><question>Who?</question><answer>Me</answer></qa_pair>"
        path = Path(self.enterContext(TemporaryDirectory())) / "questions.xml"
        connection = connection_with(tool("lookup"))
        constructor = Mock()
        with patch.dict(sys.modules, {"anthropic": Record(Anthropic=constructor)}):
            for xml in ("", "<evaluation>", "<evaluation/>", f"<wrong>{pair}</wrong>",
                        f"<evaluation>{pair}<qa_pair><question>Who?</question></qa_pair></evaluation>",
                        f"<evaluation>{pair.replace('Who?', '   ')}</evaluation>",
                        f"<evaluation>{pair.replace('Me', '   ')}</evaluation>",
                        f"<evaluation>{pair.replace('Me', '<value>Me</value>')}</evaluation>",
                        f"<evaluation>{pair.replace('Me', 'Me</answer><answer>Other')}</evaluation>"):
                path.write_text(xml)
                with self.subTest(xml=xml), self.assertRaises(evaluation.EvaluationError):
                    await evaluation.run_evaluation(path, connection, "selected", frozenset({"lookup"}))
        connection.session.list_tools.assert_not_awaited()
        constructor.assert_not_called()

    async def test_interrupted_discovery_redacts_details_and_revokes_old_approval(self):
        connection = connection_with(tool("lookup"))
        approved = frozenset({"lookup"})
        await connection.list_tools(approved)
        await connection.call_tool("lookup", {})
        connection.session.list_tools.side_effect = [
            Record(tools=[tool("lookup")], nextCursor="second"), RuntimeError("private details"),
        ]
        with self.assertRaisesRegex(evaluation.EvaluationError, "discovery") as error:
            await evaluation.run_evaluation(EXAMPLE, connection, "selected", approved)
        self.assertNotIn("private details", str(error.exception))
        with self.assertRaises(PermissionError):
            await connection.call_tool("lookup", {})
        connection.session.call_tool.assert_awaited_once()

    async def test_malformed_hints_and_unsupported_schemas_do_not_authorize_tools(self):
        for hints in ({"readOnlyHint": "false"}, {"readOnlyHint": None}, Record(readOnlyHint=None), Record(destructiveHint=0),
                      Record(readOnlyHint=1), Record(readOnlyHint=True, destructiveHint=True), "bad"):
            bad = tool("bad")
            bad.annotations = hints
            invalid = tool("invalid")
            invalid.inputSchema = {"type": "object", "oneOf": []}
            connection = connection_with(bad, invalid, tool("safe"))
            tools = await connection.list_tools(frozenset({"bad", "invalid", "safe"}))
            self.assertEqual([t["name"] for t in tools], ["safe"])
            for name in ("bad", "invalid"):
                with self.subTest(hints=hints, name=name), self.assertRaises(PermissionError):
                    await connection.call_tool(name, {})
            connection.session.call_tool.assert_not_awaited()

    async def test_schema_and_optional_switches_are_enforced_again_at_dispatch(self):
        lookup = tool("lookup")
        lookup.inputSchema = {"type": "object", "required": ["key"], "properties": {
            "key": {"type": "integer"}, "settings": {"type": "object"},
            "operation": {"type": "string"}, "persist": {"type": "boolean"},
            "filter": {"type": "object", "required": ["tags"], "properties": {
                "tags": {"type": "array", "items": {"type": "string", "enum": ["red", "blue"]}},
                "action": {"type": "string"}}}}}
        connection = connection_with(lookup)
        tools = await connection.list_tools(frozenset({"lookup"}))
        fields = tools[0]["input_schema"]["properties"]
        self.assertEqual(set(fields), {"key", "settings", "filter"})
        fields["operation"] = {"type": "string"}
        for arguments in ([1], {}, {"key": "1"}, {"key": True}, {"key": 1, "operation": "change"},
                          {"key": 1, "persist": True}, {"key": 1, "extra": 0},
                          {"key": 1, "filter": {"tags": [3]}}, {"key": 1, "filter": {"tags": ["green"]}},
                          {"key": 1, "filter": {"tags": [], "action": "change"}},
                          {"key": 1, "settings": [1]}, {"key": 1, "settings": {"x": float("inf")}}):
            with self.subTest(arguments=arguments), self.assertRaises(PermissionError):
                await connection.call_tool("lookup", arguments)
        connection.session.call_tool.assert_not_awaited()
        valid = {"key": 5, "filter": {"tags": ["red"]},
                 "settings": {"fields": ["key"], "limit": 2, "verbose": False}}
        await connection.call_tool("lookup", valid)
        connection.session.call_tool.assert_awaited_once_with("lookup", arguments=valid)

    async def test_closed_optional_data_survives_projection_but_nested_selectors_do_not(self):
        lookup = tool("lookup")
        selector = {"type": "string", "enum": ["show", "commit"]}
        lookup.inputSchema = {"type": "object", "required": ["key"], "additionalProperties": False,
                              "properties": {
                                  "key": {"type": "string"}, "view": {"type": "string", "enum": ["summary"]},
                                  "parameters": {"type": "object", "additionalProperties": False,
                                                 "properties": {"count": {"type": "integer"}, "intent": selector}},
                                  "choice": {"type": "object", "required": ["intent"],
                                             "properties": {"intent": selector}},
                                  "raw": {"type": "object"}}}
        connection = connection_with(lookup)
        tools = await connection.list_tools(frozenset({"lookup"}))
        fields = tools[0]["input_schema"]["properties"]
        self.assertEqual(fields["view"]["enum"], ["summary"])
        self.assertEqual(fields["parameters"]["properties"], {"count": {"type": "integer"}})
        self.assertNotIn("choice", fields)
        self.assertIn("additionalProperties", fields["raw"])
        for extra in ({"view": "full"}, {"parameters": {"count": "5"}},
                      {"choice": {"intent": "commit"}}, {"parameters": {"intent": "commit"}},
                      {"raw": {"intent": "commit"}}, {"raw": {"run": True}},
                      {"raw": {"deeper": {"intent": "commit"}}}):
            with self.subTest(extra=extra), self.assertRaises(PermissionError):
                await connection.call_tool("lookup", {"key": "ref", **extra})
        connection.session.call_tool.assert_not_awaited()
        valid = {"key": "ref", "view": "summary", "parameters": {"count": 5}}
        await connection.call_tool("lookup", valid)
        connection.session.call_tool.assert_awaited_once_with("lookup", arguments=valid)

    async def test_duplicate_or_missing_ids_abort_before_dispatching_the_batch(self):
        connection = connection_with(tool("lookup"))
        tools = await connection.list_tools(frozenset({"lookup"}))
        for duplicate in ("first", None, " "):
            client = Mock()
            batch = [request("first", "lookup"), request(duplicate, "lookup")]
            for block in batch:
                block.input = {}
            client.messages.create.return_value = Record(stop_reason="tool_use", content=batch)
            with self.assertRaisesRegex(evaluation.EvaluationError, "tool-use ID"):
                await evaluation.agent_loop(client, "selected", "Read?", tools, connection)
        connection.session.call_tool.assert_not_awaited()

    async def test_no_approved_tools_stops_before_model_access(self):
        connection = connection_with(tool("unknown", readOnlyHint=True))
        with patch.dict(sys.modules, {"anthropic": None}):
            with self.assertRaisesRegex(evaluation.EvaluationError, "No approved"):
                await evaluation.run_evaluation(EXAMPLE, connection, "selected", frozenset({"lookup"}))
        connection.session.call_tool.assert_not_awaited()

    async def test_later_page_can_veto_an_earlier_name_and_incomplete_discovery_denies_all(self):
        connection = connection_with()
        first = Record(tools=[tool("conflict")], nextCursor="page2")
        last = Record(tools=[tool("lookup"), tool("conflict", readOnlyHint=False)])
        connection.session.list_tools.side_effect = [first, last, first, first]
        approved = frozenset({"conflict", "lookup"})
        tools = await connection.list_tools(approved)
        self.assertEqual([item["name"] for item in tools], ["lookup"])
        connection.session.list_tools.assert_awaited_with(cursor="page2")
        with self.assertRaises(PermissionError):
            await connection.call_tool("conflict", {})
        self.assertEqual(await connection.list_tools(approved), [])
        with self.assertRaises(PermissionError):
            await connection.call_tool("lookup", {})
        connection.session.call_tool.assert_not_awaited()

    async def test_multiple_calls_are_correlated_and_failures_do_not_interrupt_the_batch(self):
        lookup = tool("lookup")
        lookup.inputSchema = {"type": "object", "required": ["id"], "properties": {"id": {"type": "string"}}}
        connection = connection_with(lookup, tool("other", readOnlyHint=True))
        tools = await connection.list_tools(frozenset({"lookup"}))
        connection.session.call_tool.side_effect = [
            Record(structuredContent={"total": 3}, content=[], isError=False),
            RuntimeError("private details"),
            Record(content=[text("no match")], isError=True),
            Record(content=[text("first"), text("second")], isError=False),
        ]
        client = Mock()
        client.messages.create.side_effect = [
            Record(stop_reason="tool_use", content=[
                text("Checking"), request("a", "lookup"), request("b", "other"),
                request("c", "lookup"), request("d", "lookup"), request("e", "lookup"),
            ]),
            Record(stop_reason="end_turn", content=[text("<summary>Done</summary>"), text("<response>3</response>")]),
        ]
        response, metrics = await evaluation.agent_loop(client, "selected", "Count?", tools, connection)
        self.assertEqual(evaluation.extract_xml_content(response, "response"), "3")
        self.assertEqual(metrics["lookup"]["count"], 4)
        self.assertEqual(metrics["other"]["count"], 1)
        self.assertEqual(connection.session.call_tool.await_args_list, [
            call("lookup", arguments={"id": identifier}) for identifier in "acde"
        ])
        self.assertEqual(client.messages.create.call_count, 2)
        for sent in client.messages.create.call_args_list:
            self.assertEqual(sent.kwargs["model"], "selected")
            self.assertEqual([item["name"] for item in sent.kwargs["tools"]], ["lookup"])
        messages = client.messages.create.call_args.kwargs["messages"]
        self.assertEqual([message["role"] for message in messages], ["user", "assistant", "user"])
        results = messages[-1]["content"]
        self.assertTrue(all(result["type"] == "tool_result" for result in results))
        self.assertEqual([result["tool_use_id"] for result in results], list("abcde"))
        self.assertEqual([result["is_error"] for result in results], [False, True, True, True, False])
        self.assertEqual(json.loads(results[0]["content"]), {"total": 3})
        self.assertNotIn("private details", str(results))
        self.assertNotIn("Traceback", str(results))
        self.assertEqual(results[3]["content"], "no match")
        self.assertEqual(results[4]["content"], "first\nsecond")

    async def test_unavailable_model_fails_without_fallback_or_private_diagnostics(self):
        client = Mock()
        client.messages.create.side_effect = RuntimeError("private details")
        with self.assertRaisesRegex(evaluation.EvaluationError, "unavailable-id") as error:
            await evaluation.agent_loop(client, "unavailable-id", "Question", [], connection_with())
        self.assertNotIn("private details", str(error.exception))
        client.messages.create.assert_called_once()
        self.assertEqual(client.messages.create.call_args.kwargs["model"], "unavailable-id")

    async def test_xml_answers_and_markdown_report(self):
        client = Mock()
        pairs = evaluation.parse_evaluation_file(EXAMPLE)
        self.assertTrue(pairs)
        client.messages.create.side_effect = [
            Record(stop_reason="end_turn", content=[text(f"<response>{pair['answer']}</response>")])
            for pair in pairs
        ]
        with patch.dict(sys.modules, {"anthropic": Record(Anthropic=lambda: client)}), redirect_stdout(io.StringIO()):
            report = await evaluation.run_evaluation(
                EXAMPLE, connection_with(tool("lookup")), "selected", frozenset({"lookup"}),
            )
        self.assertIn("# Evaluation Report", report)
        self.assertIn(f"{len(pairs)}/{len(pairs)} (100.0%)", report)
        self.assertIn(pairs[0]["question"], report)
        self.assertIn(f"**Actual Answer**: `{pairs[0]['answer']}`", report)
