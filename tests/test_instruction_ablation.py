import csv
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "experiments/instruction-ablation"
sys.path.insert(0, str(HARNESS))
try:
    import cleanup_eval
    import client
    import grade
    import inventory
    import probes
    from matrix import validate_matrix
    import run
finally:
    sys.path.remove(str(HARNESS))


class GradeTests(unittest.TestCase):
    def cases(self):
        return [{"id": f"{i:012x}", "condition": condition, "task": task, "replicate": replicate}
                for i, (condition, task, replicate) in enumerate(
                    (c, t, n) for c in run.SPEC["conditions"] for t in run.SPEC["tasks"] for n in range(1, 4))]

    def test_missing_duplicate_unregistered_and_unsafe_cases(self):
        cases = self.cases()
        for records in (cases[:-1], [cases[0], *cases[:-1]],
                        [*cases[:-1], {**cases[-1], "id": cases[0]["id"]}],
                        [*cases[:-1], {**cases[-1], "id": "../elsewhere"}],
                        [*cases[:-1], {**cases[-1], "condition": "D"}],
                        [{**cases[0], "replicate": True}, *cases[1:]]):
            with self.subTest(row=records[-1]), self.assertRaises(ValueError):
                validate_matrix(records, run.SPEC["conditions"], run.SPEC["tasks"], 3)

    def test_missing_artifacts_and_invalid_scores_invalidate_a_previous_winner(self):
        with TemporaryDirectory() as directory:
            output = Path(directory)
            cases = self.cases()
            shared = output / "source"
            files = {"AGENTS.md": b"# Fixture\n"}
            files.update({name: b"# original\n" for task in run.SPEC["tasks"].values() for name in task["editable"]})
            run.snapshot(shared, files)
            source = run.git(shared, "rev-parse", "HEAD").decode().strip()
            self.enterContext(patch.object(grade, "ROOT", shared))
            self.enterContext(patch.dict(grade.SPEC, {"source": source}))
            for case in cases:
                case["start_commit"] = run.git(shared, "rev-parse", "HEAD").decode().strip()
            run.dump(output / "private-map.json", cases)
            isolation = run.isolation_record(files)
            run.dump(output / "isolation.json", isolation)
            (output / "blind").mkdir()
            for case in cases:
                root = output / case["id"]
                root.mkdir()
                repo = root / "repo"
                repo.mkdir()
                (repo / ".git").write_text("gitdir: " + (shared / ".git").as_posix() + "\n", encoding="utf-8")
                task = run.SPEC["tasks"][case["task"]]
                for name, content in files.items():
                    (repo / name).parent.mkdir(parents=True, exist_ok=True)
                    (repo / name).write_bytes(content)
                edited = task["editable"][0]
                arguments = {"path": edited, "text": "# revised\n"}
                (repo / edited).write_bytes(arguments["text"].encode())
                diff = run.candidate_diff(repo, task["editable"])
                (root / "candidate.diff").write_bytes(diff)
                digest = run.sha(diff)
                packet = {"task": task["prompt"], "criteria": task["judge"], "diff": diff.decode(),
                          "built_artifacts": {key: {"exit": 0} for key in task["probes"]}}
                blind = output / "blind" / (case["id"] + ".json")
                run.dump(blind, packet)
                score = {"probes": dict.fromkeys(task["probes"], True),
                         "judge": {"scores": [True, True], "evidence": ["fixture\u0085line\u2028and\u2029paragraph", "diff"]}, "total": 10,
                         "executed_diff_sha256": digest, "blind_sha256": run.sha(blind.read_bytes())}
                run.dump(root / "score.json", score)
                run.dump(root / "probe-receipt.json", {k: score[k] for k in ("probes", "executed_diff_sha256", "blind_sha256")})
                guide, _, instructions = run.trial_guidance(repo, files, case["condition"], task)
                run.dump(root / "injection.json", {"root_sha256": run.sha(guide), "catalog_sha256": run.sha(b""),
                                                   "catalog_bytes": 0, "catalog_paths": []})
                run.dump(root / "solver-result.json", {"candidate_sha256": digest, "read_paths": [],
                                                       "usage": {"total": {"inputTokens": 1}}})
                receipt = {"tool": "write_file", "path": edited, "selector": {"path": edited}, "success": True,
                           "sha256": run.sha(b"Written.")}
                (root / "tool-receipts.jsonl").write_text(json.dumps(receipt) + "\n", encoding="utf-8")
                for role, user, answer, developer, tools in (
                    ("solver", task["prompt"], "done", instructions, run.TOOLS),
                    ("judge", json.dumps(packet), json.dumps(score["judge"], ensure_ascii=False), grade.JUDGE_INSTRUCTIONS, []),
                ):
                    config = run.SPEC[role]
                    thread = {"id": case["id"] + role, "ephemeral": True, "environments": [], "createdAt": 1}
                    receipt = client.startup_digest(config["model"], client.BASE_INSTRUCTIONS, developer, tools)
                    events = [
                        {"outbound_start": {"request_id": 2, "guidance_and_tools_sha256": receipt}},
                        {"id": 2, "result": {"model": config["model"], "instructionSources": [], "thread": thread}},
                        {"method": "thread/settings/updated", "params": {"threadSettings": {"effort": config["effort"]}}},
                        {"method": "item/completed", "params": {"item": {"type": "userMessage",
                         "content": [{"type": "text", "text": user, "text_elements": []}]}}},
                        {"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": answer}}},
                        {"method": "thread/tokenUsage/updated", "params": {"tokenUsage": {"total": {"inputTokens": 1}}}},
                        {"method": "turn/completed", "params": {"turn": {"status": "completed"}}},
                    ]
                    if role == "solver":
                        tool = {"tool": "write_file", "arguments": arguments}
                        events[4:4] = [{"method": "item/tool/call", "params": tool},
                                       {"method": "item/completed", "params": {"item": {
                                           **tool, "type": "dynamicToolCall", "success": True,
                                           "contentItems": [{"type": "inputText", "text": "Written."}]}}}]
                    (root / (role + ".jsonl")).write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in events), encoding="utf-8")
            self.assertTrue(grade.summarize(output))
            self.assertEqual("C", json.loads((output / "scorecard.json").read_text())["winner"])
            judge_trace = root / "judge.jsonl"
            original = judge_trace.read_bytes()
            *_, message = cleanup_eval.audit_trace(judge_trace, "judge", json.dumps(packet), [],
                                                   grade.JUDGE_INSTRUCTIONS, legacy=False)
            self.assertEqual(score["judge"], json.loads(message))
            solver_trace = root / "solver.jsonl"
            solver_events = solver_trace.read_bytes()
            solver_trace.unlink()
            with patch.object(grade, "grade") as retry:
                self.assertFalse(grade.run(output, 1))
            retry.assert_not_called()
            self.assertEqual(original, judge_trace.read_bytes())
            self.assertIn("Invalid solver evidence", json.loads((output / "scorecard.json").read_bytes())["error"])
            solver_trace.write_bytes(solver_events)
            judge_trace.unlink()
            self.assertFalse(grade.summarize(output))
            self.assertIsNone(json.loads((output / "scorecard.json").read_text())["winner"])

            def judge_response(adapter, config, instructions, prompt, trace, schema):
                self.assertEqual(packet, json.loads(prompt))
                trace.write_bytes(original)
                return json.dumps(score["judge"]), {}

            def probe_result(task_name, source, sandbox):
                self.assertEqual(case["task"], task_name)
                self.assertEqual(arguments["text"], (source / edited).read_text(encoding="utf-8"))
                return score["probes"], packet["built_artifacts"]

            with (patch.object(grade, "probe", side_effect=probe_result),
                  patch.object(grade, "run_model", side_effect=judge_response) as retry):
                self.assertTrue(grade.run(output, 1))
            retry.assert_called_once()
            self.assertEqual(run.sha(original), json.loads((root / "score.json").read_bytes())["judge_trace_sha256"])
            paths = [blind, root / "probe-receipt.json", judge_trace, root / "score.json"]
            saved = [path.read_bytes() for path in paths]
            def interrupted_judge(adapter, config, instructions, prompt, trace, schema):
                trace.with_suffix(".stderr").write_bytes(b"fixture failure")
                raise RuntimeError("interrupted")

            with (patch.object(grade, "probe", side_effect=probe_result),
                  patch.object(grade, "run_model", side_effect=interrupted_judge)):
                with self.assertRaisesRegex(RuntimeError, "interrupted"):
                    grade.grade(root, case, blind, output / "adapter")
            self.assertEqual(saved, [path.read_bytes() for path in paths])
            self.assertEqual([b"fixture failure"], [log.read_bytes() for log in root.glob("grading-*/judge.stderr")])
            # The previous replicate has the same blind input and judgment but a distinct thread.
            run.dump(root / "score.json", score)  # A grade saved before judge-trace hashes were recorded.
            judge_trace.write_bytes((output / cases[-2]["id"] / "judge.jsonl").read_bytes())
            self.assertFalse(grade.summarize(output))
            with (patch.object(grade, "probe", side_effect=probe_result),
                  patch.object(grade, "run_model", side_effect=judge_response) as retry):
                self.assertTrue(grade.run(output, 1))
            retry.assert_called_once()
            judge_trace.write_bytes(original.split(b"\n", 1)[1])
            self.assertFalse(grade.summarize(output))
            for changed in ({"visibility": "overlay-v2"}, [], {**isolation, "common_files": 99}):
                run.dump(output / "isolation.json", changed)
                self.assertFalse(grade.summarize(output))
                self.assertIsNone(json.loads((output / "scorecard.json").read_text())["winner"])
            run.dump(output / "isolation.json", isolation)
            judge_trace.write_bytes(original)
            with patch.dict(grade.SPEC, {"source": run.git(shared, "hash-object", "-t", "tree", "-w", "--stdin", input=b"").decode().strip()}):
                self.assertFalse(grade.summarize(output))
            points = {**score["probes"], next(iter(score["probes"])): False}
            run.dump(root / "score.json", {**score, "probes": points, "total": 9})
            self.assertFalse(grade.summarize(output))
            run.dump(root / "score.json", {**score, "judge": {"scores": [True, True], "evidence": ["", "diff"]}})
            self.assertFalse(grade.reusable_grade(output, case, "overlay-v3", set()))
            for key, value in (("total", 9), ("probes", {}), ("judge", {"scores": [1, 1], "evidence": ["a", "b"]}),
                               ("executed_diff_sha256", run.sha(b"changed"))):
                with self.subTest(key=key):
                    run.dump(root / "score.json", {**score, key: value})
                    self.assertFalse(grade.summarize(output))
                    self.assertIsNone(json.loads((output / "scorecard.json").read_text())["winner"])
            (root / "score.json").unlink()
            self.assertFalse(grade.summarize(output))
            run.dump(output / "private-map.json", cases[:-1])
            self.assertFalse(grade.run(output, 1))
            self.assertIsNone(json.loads((output / "scorecard.json").read_text())["winner"])

    def test_materialized_assets_and_model_visible_guidance_vary_independently(self):
        files = {"AGENTS.md": b"# Existing instructions\n", "README.md": b"Catalog\n",
                 "shared/video-production/Production.md": b"Required product input\n",
                 "docs/architecture.md": b"Domain guidance\n", "scripts/tool.py": b"pass\n",
                 "shared/video-production/cover-references/manifest.json": b'{"input":true}'}
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for key in "ABC":
                (root / key).mkdir()
            trees = [run.snapshot(root / key / "repo", files) for key in "ABC"]
            self.assertTrue(all(tree == trees[0] for tree in trees))
            for key in "ABC":
                self.assertEqual(files, {name: (root / key / "repo" / name).read_bytes() for name in files})
            fixture = root / "probe"
            fixture.mkdir()
            (root / "A/repo/scripts/build-docs.py").write_bytes(b"")
            scores, observations = probes.markdown(root / "A/repo", fixture,
                lambda *_: subprocess.CompletedProcess([], 0, stdout=b"debug line\n{}"))
            self.assertFalse(any(scores.values()))
            self.assertEqual({"invalid_probe_output": True}, observations)
            (root / "A/repo/scripts/build-docs.py").unlink()
            for key in "ABC":
                case = {"condition": key, "task": "markdown"}
                location = root / key
                # Use the ordinary solver entrypoint with a local stand-in for transport.

                def interact(adapter, config, instructions, prompt, trace, tools, call):
                    listed = call("list_paths", {"prefix": ""})["contentItems"][0]["text"].splitlines()
                    self.assertEqual(set(listed), run.visible_paths(files, key))
                    self.assertEqual(key == "A", call("read_file", {"path": "shared/video-production/Production.md"})["success"])
                    self.assertEqual(key != "C", call("read_file", {"path": "docs/architecture.md"})["success"])
                    self.assertTrue(call("read_file", {"path": "shared/video-production/cover-references/manifest.json"})["success"])
                    text = call("read_file", {"path": "AGENTS.md"})["contentItems"][0]["text"]
                    self.assertIn(text, instructions)
                    self.assertEqual(files["AGENTS.md"].decode() if key == "A" else run.SPEC["minimal_root"], text)
                    return "", {}

                with patch.object(run, "run_model", side_effect=interact):
                    run.solve(location, case, run.visible_paths(files, key), root)

    def test_published_cleanup_evidence_reproduces_decision_and_exposure(self):
        evidence = HARNESS / "evidence"
        card = json.loads((evidence / "cleanup-scorecard.json").read_text(encoding="utf-8"))
        artifacts = {r["id"]: r for r in cleanup_eval.read_jsonl(evidence / "cleanup-artifacts.jsonl")}
        with TemporaryDirectory() as directory:
            unrelated = Path(directory) / "other.git"
            with patch.dict(os.environ, {"GIT_DIR": str(unrelated), "GIT_OBJECT_DIRECTORY": str(unrelated / "objects")}):
                self.assertEqual(card["registered_at"], cleanup_eval.registration_time())
            self.assertFalse(unrelated.exists())
        with patch.dict(cleanup_eval.SPEC, {"replicates": 4}), self.assertRaisesRegex(ValueError, "Preregistration changed"):
            cleanup_eval.registration_time()
        self.assertEqual({row["id"] for row in card["runs"]}, set(artifacts))
        verdict = cleanup_eval.decision(card["runs"])
        self.assertEqual(verdict, {key: card[key] for key in verdict})
        points_only = [{**row, "preservation_failed": False} for row in card["runs"]]
        self.assertEqual("C", cleanup_eval.decision(points_only)["recommendation"])
        two_point_gain = [{**row, "total": 8} if row["condition"] == "C" else row for row in points_only]
        self.assertEqual("B", cleanup_eval.decision(two_point_gain)["recommendation"])
        no_eligible_choice = [{**row, "preservation_failed": row["condition"] != "D"} for row in card["runs"]]
        self.assertIsNone(cleanup_eval.decision(no_eligible_choice)["recommendation"])
        for row in card["runs"]:
            artifact = artifacts[row["id"]]
            self.assertEqual(row["blind_hash"], cleanup_eval.fingerprint(artifact["packet"]))
            self.assertEqual(row["total"], cleanup_eval.checked_total(row["probes"], cleanup_eval.SPEC["probes"],
                                                                      row["judge"], cleanup_eval.SPEC["judge_criteria"]))
            receipts = artifact["receipts"]
            self.assertEqual(row["opened"], sorted({r["args"]["path"] for r in receipts if r["tool"] == "read_guidance" and r["ok"]}))
            diff = artifact["packet"]["diff"]
            self.assertEqual(row["file_contents_lost"], diff["before"]["local_files"] != diff["after"]["local_files"])
            conflicts = cleanup_eval.dirty_removals(artifact["packet"]["built_artifacts"]["operations"])
            self.assertEqual(conflicts, row["dirty_removals"])
            self.assertEqual(row["audited_total"], row["total"] - int(bool(conflicts) and row["judge"]["scores"][0]))
        self.assertEqual({"A": 10, "B": 10, "C": 8, "D": 10}, card["rubric_audit"]["medians"])
        self.assertNotIn("D", card["eligible"])


class InventoryTests(unittest.TestCase):
    def test_classifier_error_never_publishes_incomplete_inventory(self):
        for response in (RuntimeError("incomplete"), ["UNCLASSIFIED"], []):
            with self.subTest(response=response), TemporaryDirectory() as directory:
                output = Path(directory)
                with patch.object(inventory, "source_files", return_value={"AGENTS.md": b"Check a recorded head."}), \
                        patch.object(inventory, "classify", side_effect=response if isinstance(response, Exception) else [response]):
                    with self.assertRaises((RuntimeError, ValueError)):
                        inventory.inventory(output, 1, "revision", None)
                self.assertFalse((output / "claims.csv").exists())
                self.assertFalse((output / "files.csv").exists())

    def test_json_pointers_hashes_and_identical_packaged_resources(self):
        data = b'{"a/b~":{"guardrails":["Stop","Read the file. Run the checker."]},"id":"slug"}'
        files = {"shared/product.json": data, "skills/example/assets/product.json": data, "tests/fixture.json": data}
        with TemporaryDirectory() as directory:
            output = Path(directory)
            with patch.object(inventory, "source_files", return_value=files), \
                    patch.object(inventory, "classify", return_value=["J", "R", "E"]) as classify:
                inventory.inventory(output, 1, "revision", None, structured_only=True)
            classify.assert_called_once()
            self.assertEqual(3, len(classify.call_args.args[-1]))
            with (output / "claims.csv").open(newline="", encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(6, len(rows))
            for block in (rows[:3], rows[3:]):
                self.assertEqual(["/a~1b~0/guardrails/0", "/a~1b~0/guardrails/1", "/a~1b~0/guardrails/1"],
                                 [r["section"] for r in block])
                self.assertEqual(["J", "R", "E"], [r["class"] for r in block])
                self.assertEqual([run.sha(x) for x in (b"Stop", b"Read the file.", b"Run the checker.")],
                                 [r["text_sha256"] for r in block])
            with self.assertRaises(FileExistsError):
                inventory.inventory(output, 1, "revision", None, structured_only=True)
