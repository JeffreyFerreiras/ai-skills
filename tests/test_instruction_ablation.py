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
    import evidence
    import grade
    import inventory
    import probes
    from matrix import validate_matrix
    import run
    from trial_receipts import verify_judge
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

    def cohort(self, passes_judge=None, edits=None):
        output = Path(self.enterContext(TemporaryDirectory()))
        cases = self.cases()
        shared = output / "source"
        files = {"AGENTS.md": b"# Fixture\n", "shared/video-production/Production.md": b"Product input\n"}
        files.update({name: b"# original\n" for task in run.SPEC["tasks"].values() for name in task["editable"]})
        run.snapshot(shared, files)
        source = run.git(shared, "rev-parse", "HEAD").decode().strip()
        self.enterContext(patch.object(grade, "ROOT", shared))
        self.enterContext(patch.dict(grade.SPEC, {"source": source}))
        for case in cases:
            case["start_commit"] = source
        run.dump(output / "private-map.json", cases)
        isolation = run.isolation_record(files, cases)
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
            slot = case["condition"], case["task"], case["replicate"]
            arguments = {"path": edited, "text": (edits or {}).get(slot, "# revised\n")}
            (repo / edited).write_bytes(arguments["text"].encode())
            diff = run.candidate_diff(repo, task["editable"])
            (root / "candidate.diff").write_bytes(diff)
            digest = run.sha(diff)
            packet = {"task": task["prompt"], "criteria": task["judge"], "diff": grade.scrub(diff.decode()),
                      "built_artifacts": {key: {"exit": 0} for key in task["probes"]}}
            blind = output / "blind" / (case["id"] + ".json")
            run.dump(blind, packet)
            verdict = True if passes_judge is None else passes_judge(case)
            score = {"probes": dict.fromkeys(task["probes"], True),
                     "judge": {"scores": [verdict, verdict], "evidence": ["fixture\u0085line\u2028and\u2029paragraph", "diff"]},
                     "total": len(task["probes"]) + 2 * verdict,
                     "executed_diff_sha256": digest, "blind_sha256": run.sha(blind.read_bytes())}
            run.dump(root / "score.json", score)
            run.dump(root / "probe-receipt.json", {k: score[k] for k in ("probes", "executed_diff_sha256", "blind_sha256")})
            guide, _, instructions = run.trial_guidance(repo, files, case["condition"], task)
            run.dump(root / "injection.json", {"root_sha256": run.sha(guide), "catalog_sha256": run.sha(b""),
                                               "catalog_bytes": 0, "catalog_paths": []})
            run.dump(root / "solver-result.json", {"assignment": run.trial_assignment(case), "candidate_sha256": digest, "read_paths": [],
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
        return output, cases

    def test_replicate_assignments_survive_reordering_and_reject_repair_with_a_swapped_pair(self):
        output, cases = self.cohort(lambda c: c["condition"] == "A" and c["replicate"] != 1)
        manifest = output / "private-map.json"
        isolation_file = output / "isolation.json"
        isolation = json.loads(isolation_file.read_bytes())
        run.dump(manifest, list(reversed(cases)))
        self.assertEqual("A", grade.scorecard(output)["winner"])
        altered = [dict(c) for c in cases]
        first, last = [c for c in altered if c["condition"] == "A" and c["task"] == "bundle" and c["replicate"] != 2]
        first["replicate"], last["replicate"] = last["replicate"], first["replicate"]
        run.dump(manifest, altered)
        with patch.object(grade, "grade") as unexpected:
            self.assertFalse(grade.run(output, 1))
            unexpected.assert_not_called()
        card = json.loads((output / "scorecard.json").read_bytes())
        self.assertIsNone(card["winner"])
        self.assertIn("trial assignments", card["error"])
        # Even an updated cohort digest cannot override the independent assignment saved by each solver.
        isolation["assignment_sha256"] = run.isolation_record([], altered)["assignment_sha256"]
        run.dump(isolation_file, isolation)
        with self.assertRaisesRegex(ValueError, "different registered trial assignment"):
            grade.scorecard(output)
        # Earlier complete checkouts stored the pairing only in the private map.
        del isolation["assignment_sha256"]
        run.dump(isolation_file, isolation)
        run.dump(manifest, cases)
        self.assertEqual("A", grade.scorecard(output)["winner"])
        for c in cases:
            path = output / c["id"] / "solver-result.json"
            receipt = json.loads(path.read_bytes())
            del receipt["assignment"]
            run.dump(path, receipt)
        run.dump(manifest, cases)
        with self.assertRaisesRegex(ValueError, "pairing-sensitive"):
            grade.scorecard(output)
        run.dump(manifest, altered)
        with self.assertRaisesRegex(ValueError, "pairing-sensitive"):
            grade.scorecard(output)
        same_scores = [{**c, "total": 10} for c in cases]
        grade.check_unbound_pairing(same_scores, {"A": 10, "B": 10, "C": 10}, set())

    def test_complete_export_distinguishes_tracked_listable_read_and_injected_guidance(self):
        output, _ = self.cohort()
        self.assertTrue(grade.summarize(output))
        published = output / "published"
        with patch.object(run, "ROOT", output / "source"):
            files = run.source_files(run.SPEC["source"])
        with patch.object(evidence, "source_files", return_value=files):
            evidence.export(output, published)
        with (published / "exposure.csv").open(newline="", encoding="utf-8") as stream:
            rows = {row["path"]: row for row in csv.DictReader(stream)}
        product = rows["shared/video-production/Production.md"]
        self.assertEqual(["1", "1", "1"], [product["present_" + c] for c in "ABC"])
        self.assertEqual(["1", "0", "0"], [product["listable_" + c] for c in "ABC"])
        self.assertEqual(["0", "0", "0"], [product["runs_with_read_" + c] for c in "ABC"])
        self.assertEqual("0", product["root_injected"])
        self.assertEqual("1", rows["AGENTS.md"]["root_injected"])

    def stub_workers(self, output, cases):
        answers = {}
        fixtures = {}
        sources = {}
        for case in cases:
            directory = output / case["id"]
            saved = grade.read_grade(output, case, "overlay-v3")
            packet = json.loads(saved.blind.read_bytes())
            trace = (saved.artifacts / "judge.jsonl").read_bytes()
            answers[directory.name] = (trace, saved.score["judge"], packet)
            fixtures[case["task"]] = (saved.score["probes"], packet["built_artifacts"])
            edited = run.SPEC["tasks"][case["task"]]["editable"][0]
            sources.setdefault(case["task"], set()).add((directory / "repo" / edited).read_bytes())

        def judge_response(adapter, config, instructions, prompt, trace, schema):
            case_id = trace.parent.parent.name
            original, verdict, expected = answers[case_id]
            self.assertEqual(expected, json.loads(prompt))
            trace.write_bytes(original.replace((case_id + "judge").encode(), trace.parent.name.encode()))
            return json.dumps(verdict), {}

        def probe_result(task_name, source, sandbox):
            edited = run.SPEC["tasks"][task_name]["editable"][0]
            self.assertIn((source / edited).read_bytes(), sources[task_name])
            return fixtures[task_name]

        self.enterContext(patch.object(grade, "probe", side_effect=probe_result))
        return self.enterContext(patch.object(grade, "run_model", side_effect=judge_response))

    def block_publication(self, target):
        if os.name == "nt":
            return target.open("rb")  # A real Windows sharing violation on the final rename.
        replace = Path.replace

        def fail_at_commit(source, destination):
            if destination == target:
                raise PermissionError("score is in use")
            return replace(source, destination)

        return patch.object(Path, "replace", fail_at_commit)

    def test_missing_artifacts_and_invalid_scores_invalidate_a_previous_winner(self):
        output, cases = self.cohort()
        case = cases[-1]
        root = output / case["id"]
        score = json.loads((root / "score.json").read_bytes())
        isolation = json.loads((output / "isolation.json").read_bytes())
        packet = json.loads((output / "blind" / (case["id"] + ".json")).read_bytes())
        self.assertTrue(grade.summarize(output))
        self.assertEqual("C", json.loads((output / "scorecard.json").read_bytes())["winner"])
        judge_trace = root / "judge.jsonl"
        original = judge_trace.read_bytes()
        *_, message = cleanup_eval.audit_trace(judge_trace, "judge", json.dumps(packet), [],
                                               grade.JUDGE_INSTRUCTIONS, legacy=False)
        self.assertEqual(score["judge"], json.loads(message))
        self.assertEqual(case["id"] + "judge", verify_judge(root, score["judge"], "overlay-v3", packet, grade.JUDGE_INSTRUCTIONS))
        solver_trace = root / "solver.jsonl"
        solver_events = solver_trace.read_bytes()
        solver_trace.unlink()
        with patch.object(grade, "grade") as retry:
            self.assertFalse(grade.run(output, 1))
        retry.assert_not_called()
        self.assertEqual(original, judge_trace.read_bytes())
        self.assertIn("Invalid solver evidence", json.loads((output / "scorecard.json").read_bytes())["error"])
        solver_trace.write_bytes(solver_events)
        judge_trace.write_bytes(original.split(b"\n", 1)[1])
        self.assertFalse(grade.summarize(output))
        judge_trace.write_bytes(original)
        for changed in ({"visibility": "overlay-v2"}, [], {**isolation, "common_files": 99}):
            run.dump(output / "isolation.json", changed)
            self.assertFalse(grade.summarize(output))
            self.assertIsNone(json.loads((output / "scorecard.json").read_bytes())["winner"])
        run.dump(output / "isolation.json", isolation)
        empty_tree = run.git(output / "source", "hash-object", "-t", "tree", "-w", "--stdin", input=b"").decode().strip()
        with patch.dict(grade.SPEC, {"source": empty_tree}):
            self.assertFalse(grade.summarize(output))
        points = {**score["probes"], next(iter(score["probes"])): False}
        run.dump(root / "score.json", {**score, "probes": points, "total": 9})
        self.assertFalse(grade.summarize(output))
        for key, value in (("total", 9), ("probes", {}), ("judge", {"scores": [1, 1], "evidence": ["a", "b"]}),
                           ("judge", {"scores": [True, True], "evidence": ["", "diff"]}),
                           ("executed_diff_sha256", run.sha(b"changed"))):
            with self.subTest(key=key):
                run.dump(root / "score.json", {**score, key: value})
                self.assertFalse(grade.summarize(output))
                self.assertIsNone(json.loads((output / "scorecard.json").read_bytes())["winner"])
        (root / "score.json").unlink()
        self.assertFalse(grade.summarize(output))
        run.dump(output / "private-map.json", cases[:-1])
        self.assertFalse(grade.run(output, 1))
        self.assertIsNone(json.loads((output / "scorecard.json").read_bytes())["winner"])

    def test_resume_checks_all_claimants_before_reusing_a_judge(self):
        output, cases = self.cohort()
        pair = cases[-2:]
        trials = [output / case["id"] for case in pair]
        traces = [(root / "judge.jsonl").read_bytes() for root in trials]
        score = json.loads((trials[0] / "score.json").read_bytes())
        worker = self.stub_workers(output, pair)
        for owner in (0, 1):
            copy = 1 - owner
            for root in trials:
                (root / "judge.jsonl").write_bytes(traces[owner])
            pinned = {**score, "judge_trace_sha256": run.sha(traces[owner])}
            run.dump(trials[owner] / "score.json", pinned)
            run.dump(trials[copy] / "score.json", score)
            for order in (pair, pair[::-1]):
                self.assertEqual([pair[copy]], grade.pending_grades(output, order, "overlay-v3", set()))
            thread = pair[owner]["id"] + "judge"
            self.assertEqual(pair, grade.pending_grades(output, pair, "overlay-v3", {thread}))
            run.dump(trials[copy] / "score.json", pinned)
            self.assertEqual(pair, grade.pending_grades(output, pair, "overlay-v3", set()))
            run.dump(trials[copy] / "score.json", score)
            run.dump(trials[owner] / "score.json", {**pinned, "total": 0})
            self.assertEqual(pair, grade.pending_grades(output, pair, "overlay-v3", set()))
            run.dump(trials[owner] / "score.json", pinned)

        self.assertTrue(grade.run(output, 2))
        worker.assert_called_once()
        self.assertEqual(trials[copy], worker.call_args.args[4].parent.parent)
        self.assertEqual(traces[owner], (trials[owner] / "judge.jsonl").read_bytes())
        bound = grade.read_grade(output, pair[copy], "overlay-v3")
        run.dump(trials[owner] / "score.json", bound.score)
        (trials[owner] / "judge.jsonl").write_bytes((bound.artifacts / "judge.jsonl").read_bytes())
        self.assertEqual([pair[owner]], grade.pending_grades(output, pair, "overlay-v3", set()))

    def test_partial_duplicate_repair_remembers_the_other_unbound_claim(self):
        output, cases = self.cohort()
        pair = cases[-2:]
        first, last = (output / case["id"] for case in pair)
        worker = self.stub_workers(output, pair)
        (last / "judge.jsonl").write_bytes((first / "judge.jsonl").read_bytes())
        self.assertEqual(pair, grade.pending_grades(output, pair, "overlay-v3", set()))
        with self.block_publication(last / "score.json"):
            self.assertFalse(grade.run(output, 2))
        self.assertEqual(2, worker.call_count)
        self.assertIsNone(json.loads((output / "scorecard.json").read_bytes())["winner"])
        self.assertEqual([pair[1]], grade.pending_grades(output, pair, "overlay-v3", set()))
        worker.reset_mock()
        self.assertTrue(grade.run(output, 2))
        worker.assert_called_once()
        self.assertEqual(last, worker.call_args.args[4].parent.parent)
        self.assertEqual("C", grade.scorecard(output)["winner"])

    def threshold_cases(self, edits=None):
        def passes_judge(case):
            return case["condition"] == "A" and (case["task"], case["replicate"]) != ("markdown", 1)

        output, cases = self.cohort(passes_judge, edits)
        copy, donor = [case for case in cases if case["task"] == "markdown" and case["replicate"] == 2
                       and case["condition"] in ("A", "C")]
        return output, copy, donor

    def test_regrading_the_copy_restores_the_registered_two_point_decision(self):
        output, copy, donor = self.threshold_cases()
        worker = self.stub_workers(output, [copy])
        expected = grade.scorecard(output)
        self.assertEqual({"A": 10, "B": 8, "C": 8}, expected["medians"])
        self.assertEqual("A", expected["winner"])
        owner = output / donor["id"]
        copied = output / copy["id"]
        trace = (owner / "judge.jsonl").read_bytes()
        low_score = json.loads((owner / "score.json").read_bytes())
        run.dump(owner / "score.json", {**low_score, "judge_trace_sha256": run.sha(trace)})
        (copied / "judge.jsonl").write_bytes(trace)
        run.dump(copied / "score.json", low_score)
        self.assertFalse(grade.summarize(output))
        self.assertTrue(grade.run(output, 2))
        worker.assert_called_once()
        self.assertEqual(copied, worker.call_args.args[4].parent.parent)
        actual = json.loads((output / "scorecard.json").read_bytes())
        self.assertEqual(expected["medians"], actual["medians"])
        self.assertEqual(expected["winner"], actual["winner"])

    def test_damaged_generation_retains_ownership_of_its_judgment(self):
        output, copy, donor = self.threshold_cases()
        worker = self.stub_workers(output, [copy, donor])
        owner, copied = output / donor["id"], output / copy["id"]
        grade.grade(owner, donor, output / "adapter")
        bound = grade.read_grade(output, donor, "overlay-v3")
        (copied / "judge.jsonl").write_bytes((bound.artifacts / "judge.jsonl").read_bytes())
        run.dump(copied / "score.json", bound.score)
        # Older bound receipts contain only a digest. It identifies the copy even if the original trace is lost.
        record = json.loads((owner / "score.json").read_bytes())
        record.pop("judge_thread")
        for path in (owner / "score.json", bound.artifacts / "score.json"):
            run.dump(path, record)
        for path in (owner / "score.json", bound.artifacts / "score.json", bound.artifacts / "judge.jsonl"):
            with self.subTest(damaged=path):
                original = path.read_bytes()
                path.unlink()
                self.assertEqual([copy, donor], grade.pending_grades(output, [copy, donor], "overlay-v3", set()))
                path.write_bytes(original)
        with (owner / "score.json").open("ab") as stream:
            stream.write(b"\n")
        worker.reset_mock()
        self.assertTrue(grade.run(output, 2))
        self.assertEqual(2, worker.call_count)
        self.assertEqual({copied, owner}, {call.args[4].parent.parent for call in worker.call_args_list})
        self.assertEqual({"A": 10, "B": 8, "C": 8}, grade.scorecard(output)["medians"])

    def test_resume_reuses_a_grade_published_before_interruption(self):
        output, case, _ = self.threshold_cases()
        worker = self.stub_workers(output, [case])
        copied = output / case["id"]
        # Interrupt after the authoritative rename, before the coordinator acknowledges the repair.
        marker = copied / "grade-error.json"
        run.dump(marker, {"error": "retry"})
        unlink = Path.unlink

        def interrupt_after_publication(path, *args, **kwargs):
            if path == marker:
                self.assertEqual(json.loads(marker.read_bytes())["generation"],
                                 json.loads((copied / "score.json").read_bytes())["generation"])
                raise KeyboardInterrupt
            return unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", interrupt_after_publication), self.assertRaises(KeyboardInterrupt):
            grade.run(output, 1)
        publication = (copied / "score.json").read_bytes()
        self.assertIsNone(json.loads((output / "scorecard.json").read_bytes())["winner"])
        worker.reset_mock()
        self.assertTrue(grade.run(output, 1))
        worker.assert_not_called()
        self.assertFalse(marker.exists())
        self.assertEqual(publication, (copied / "score.json").read_bytes())
        self.assertEqual("A", json.loads((output / "scorecard.json").read_bytes())["winner"])

    def test_orphaned_transcript_identifies_a_reserialized_copy_without_either_score(self):
        output, copy, donor = self.threshold_cases({("A", "markdown", 2): "# revised 123abcd\n",
                                                    ("C", "markdown", 2): "# revised 456abcd\n"})
        worker = self.stub_workers(output, [copy, donor])
        owner, copied = output / donor["id"], output / copy["id"]
        grade.grade(owner, donor, output / "adapter")
        bound = grade.read_grade(output, donor, "overlay-v3")
        original = grade.read_grade(output, copy, "overlay-v3")
        self.assertNotEqual(original.score["executed_diff_sha256"], bound.score["executed_diff_sha256"])
        self.assertEqual(original.blind.read_bytes(), bound.blind.read_bytes())
        trace = (bound.artifacts / "judge.jsonl").read_bytes()
        reserialized = trace.replace(b"\r\n", b"\n") + b"\n"
        self.assertNotEqual(trace, reserialized)
        (copied / "judge.jsonl").write_bytes(reserialized)
        run.dump(copied / "score.json", {**original.score, "judge": bound.score["judge"], "total": bound.score["total"],
                                         "judge_trace_sha256": run.sha(reserialized)})
        grade.checked_grade(copied, copy, "overlay-v3", grade.read_grade(output, copy, "overlay-v3"))
        # A digest-only generation without its trace cannot clear an otherwise indistinguishable copy.
        binding = json.loads((owner / "score.json").read_bytes())
        binding.pop("judge_thread")
        for path in (owner / "score.json", bound.artifacts / "score.json"):
            run.dump(path, binding)
        (bound.artifacts / "judge.jsonl").unlink()
        self.assertEqual([copy, donor], grade.pending_grades(output, [copy, donor], "overlay-v3", set()))
        (bound.artifacts / "judge.jsonl").write_bytes(trace)
        (owner / "score.json").unlink()
        (bound.artifacts / "score.json").unlink()
        solver = owner / "solver-result.json"
        original_solver = solver.read_bytes()
        solver.unlink()
        with patch.object(grade, "grade") as unexpected:
            self.assertFalse(grade.run(output, 2))
            unexpected.assert_not_called()
        self.assertIn("Invalid solver evidence", json.loads((output / "scorecard.json").read_bytes())["error"])
        solver.write_bytes(original_solver)
        worker.reset_mock()
        self.assertTrue(grade.run(output, 2))
        self.assertEqual({copied, owner}, {call.args[4].parent.parent for call in worker.call_args_list})
        self.assertEqual(2, worker.call_count)
        score = json.loads((output / "scorecard.json").read_bytes())
        self.assertEqual({"A": 10, "B": 8, "C": 8}, score["medians"])
        self.assertEqual("A", score["winner"])

    def test_contradictory_metadata_does_not_displace_an_independent_judge(self):
        output, cases = self.cohort()
        damaged, other = cases[-2:]
        pair = [damaged, other]
        self.stub_workers(output, pair)
        first, second = (output / case["id"] for case in pair)
        correct = json.loads((first / "score.json").read_bytes())
        run.dump(first / "score.json", {**correct, "judge_trace_sha256": run.sha((second / "judge.jsonl").read_bytes())})
        self.assertEqual([damaged], grade.pending_grades(output, pair, "overlay-v3", set()))
        for root, case in zip((first, second), pair):
            grade.grade(root, case, output / "adapter")
        saved = grade.read_grade(output, damaged, "overlay-v3")
        altered = json.loads((first / "score.json").read_bytes())
        altered["judge_thread"] = grade.read_grade(output, other, "overlay-v3").thread
        run.dump(saved.artifacts / "score.json", altered)
        self.assertEqual([damaged], grade.pending_grades(output, pair, "overlay-v3", set()))

    def test_unreadable_judge_invalidates_the_winner_without_replacing_evidence(self):
        output, cases = self.cohort()
        case = cases[-1]
        trace = output / case["id"] / "judge.jsonl"
        read_bytes = Path.read_bytes
        reads = []

        def counting_read(path):
            if path == trace:
                reads.append(path)
            return read_bytes(path)

        with patch.object(Path, "read_bytes", counting_read):
            self.assertEqual([], grade.pending_grades(output, [case], "overlay-v3", set()))
        self.assertEqual([trace], reads)
        self.assertTrue(grade.summarize(output))

        def deny_read(path):
            if path == trace:
                raise PermissionError("trace in use")
            return read_bytes(path)

        with patch.object(Path, "read_bytes", deny_read), patch.object(grade, "run_model") as model:
            self.assertFalse(grade.run(output, 1))
            model.assert_not_called()
        self.assertIsNone(json.loads((output / "scorecard.json").read_bytes())["winner"])

    def test_locked_acknowledgement_allows_a_verified_winner(self):
        output, cases = self.cohort()
        case = cases[-1]
        root = output / case["id"]
        worker = self.stub_workers(output, [case])
        grade.grade(root, case, output / "adapter")
        record = (root / "score.json").read_bytes()
        marker = root / "grade-error.json"
        run.dump(marker, {"generation": json.loads(record)["generation"], "status": "pending"})
        grade.invalidate(output, "Interrupted")
        unlink = Path.unlink

        def file_in_use(path, *args, **kwargs):
            if path == marker:
                raise PermissionError("marker in use")
            return unlink(path, *args, **kwargs)

        lock = marker.open("rb") if os.name == "nt" else patch.object(Path, "unlink", file_in_use)
        worker.reset_mock()
        with lock:
            self.assertTrue(grade.run(output, 1))
            self.assertTrue(marker.exists())
            self.assertEqual("C", json.loads((output / "scorecard.json").read_bytes())["winner"])
        worker.assert_not_called()
        self.assertEqual(record, (root / "score.json").read_bytes())

    def test_interrupted_grades_preserve_every_committed_file_and_retry(self):
        output, cases = self.cohort()
        case = cases[-1]
        root = output / case["id"]
        worker = self.stub_workers(output, [case])
        for prior in ("flat", "generation"):
            saved = grade.read_grade(output, case, "overlay-v3")
            files = [saved.blind, saved.artifacts / "probe-receipt.json", saved.artifacts / "judge.jsonl", root / "score.json"]
            if prior == "generation":
                files.append(saved.artifacts / "score.json")
            before = {path: path.read_bytes() for path in files}
            # A previous worker error requires repair even when the old score can still be read.
            run.dump(root / "grade-error.json", {"error": "retry"})
            generations = set(root.glob("grading-*"))
            with self.block_publication(root / "score.json"):
                self.assertFalse(grade.run(output, 1))
            self.assertEqual(before, {path: path.read_bytes() for path in files})
            self.assertIsNone(json.loads((output / "scorecard.json").read_bytes())["winner"])
            self.assertFalse(grade.summarize(output))
            attempt, = set(root.glob("grading-*")) - generations
            self.assertEqual(before[root / "score.json"], (attempt / "previous-score.json").read_bytes())
            candidate = json.loads((attempt / "score.json").read_bytes())
            self.assertEqual(case["id"], candidate["trial_id"])
            self.assertEqual(attempt.name, candidate["generation"])
            self.assertEqual(run.sha((attempt / "judge.jsonl").read_bytes()), candidate["judge_trace_sha256"])
            self.assertEqual(run.sha((attempt / "blind.json").read_bytes()), candidate["blind_sha256"])
            self.assertEqual(candidate["probes"], json.loads((attempt / "probe-receipt.json").read_bytes())["probes"])
            self.assertTrue(grade.run(output, 1))
            self.assertFalse((root / "grade-error.json").exists())
            self.assertEqual("C", json.loads((output / "scorecard.json").read_bytes())["winner"])
        self.assertEqual(4, worker.call_count)

        saved = grade.read_grade(output, case, "overlay-v3")
        published = (root / "score.json").read_bytes()

        def interrupted_judge(adapter, config, instructions, prompt, trace, schema):
            trace.with_suffix(".stderr").write_bytes(b"fixture failure")
            raise RuntimeError("interrupted")

        with patch.object(grade, "run_model", side_effect=interrupted_judge), self.assertRaisesRegex(RuntimeError, "interrupted"):
            grade.grade(root, case, output / "adapter")
        self.assertEqual(published, (root / "score.json").read_bytes())
        self.assertEqual([b"fixture failure"], [log.read_bytes() for log in root.glob("grading-*/judge.stderr")])
        (saved.artifacts / "judge.jsonl").unlink()
        self.assertFalse(grade.summarize(output))
        self.assertTrue(grade.run(output, 1))
        self.assertEqual(5, worker.call_count)

    def test_concurrent_coordinator_leaves_the_active_cohort_alone(self):
        output = Path(self.enterContext(TemporaryDirectory()))

        def check_competitor(*unused):
            result = subprocess.run([sys.executable, "-B", str(HARNESS / "grade.py"), str(output)], capture_output=True)
            self.assertEqual(1, result.returncode)
            self.assertIn(b"holds the cohort lock", result.stdout)
            self.assertFalse((output / "scorecard.json").exists())
            return True

        with patch.object(grade, "grade_cohort", side_effect=check_competitor):
            self.assertTrue(grade.run(output, 1))
        with patch.object(grade, "grade_cohort", return_value=True) as resumed:
            self.assertTrue(grade.run(output, 1))
            resumed.assert_called_once()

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
            for number, key in enumerate("ABC", 1):
                location = root / key
                case = {"id": f"{number:012x}", "condition": key, "task": "markdown", "replicate": 1,
                        "start_commit": run.git(location / "repo", "rev-parse", "HEAD").decode().strip()}
                # Use the ordinary solver entrypoint with a local stand-in for transport.

                def interact(adapter, config, instructions, prompt, trace, tools, call):
                    self.assertNotIn(case["id"], instructions + prompt)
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
                result = json.loads((location / "solver-result.json").read_bytes())
                self.assertEqual(case, result["assignment"])

    def test_published_cleanup_evidence_reproduces_decision_and_exposure(self):
        evidence = HARNESS / "evidence"
        card = json.loads((evidence / "cleanup-scorecard.json").read_text(encoding="utf-8"))
        artifacts = {r["id"]: r for r in cleanup_eval.read_jsonl(evidence / "cleanup-artifacts.jsonl")}
        with TemporaryDirectory() as directory:
            unrelated = Path(directory) / "other.git"
            env = {**os.environ, "GIT_DIR": str(unrelated), "GIT_OBJECT_DIRECTORY": str(unrelated / "objects")}
            registered = subprocess.check_output(
                [sys.executable, "-B", "-c", "import cleanup_eval; print(cleanup_eval.registration_time())"],
                cwd=HARNESS, env=env, text=True)
            self.assertEqual(card["registered_at"], int(registered))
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
