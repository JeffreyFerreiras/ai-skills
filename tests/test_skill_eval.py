"""Behavioral controls for the skill-eval runner. No account or model calls."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "skills/skill-eval/scripts"
sys.path.insert(0, str(SCRIPTS))
try:
    import evaluate
    import transport
finally:
    sys.path.pop(0)


class SkillEvalTests(unittest.TestCase):
    def test_external_adapter_gets_the_same_empty_directory_in_each_mode(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "other"
            skill.mkdir()
            (skill / "SKILL.md").write_text(
                "---\nname: other\ndescription: Tests a third skill\n---\nOne\nTwo\n", encoding="utf-8")
            case = root / "other.py"
            case.write_text(
                "def prepare(skill):\n"
                "    return dict(prompt='Task', root='', tools=[], schema=None, criteria=['a', 'b'], trim='Two')\n"
                "class Trial:\n"
                "    def __init__(self, directory, task):\n"
                "        self.initial = sorted(p.name for p in directory.iterdir())\n"
                "        self.directory = directory\n"
                "        (directory / 'fixture.txt').touch()\n",
                encoding="utf-8")
            plan = evaluate.register(skill, case, None, 7)
            adapter = evaluate.load_case(case)
            self.assertEqual(evaluate.digest([]), plan["initial"])
            for _ in range(2):
                with evaluate.fixture(adapter, plan, "full") as (trial, model, _):
                    self.assertEqual([], trial.initial)
                    self.assertFalse(model.is_relative_to(trial.directory))
                    self.assertEqual([], list(model.iterdir()))

    def test_condition_exposure(self):
        task = {"root": "fixed", "catalog": {"skill": "description"}, "tools": [],
                "bodies": {"full": "whole", "trimmed": "part", "withheld": "", "discovery": ""}}
        base, tools = evaluate.interface(task, "withheld")
        self.assertIn("description", base)
        self.assertFalse(tools)
        for condition, body in (("full", "whole"), ("trimmed", "part")):
            self.assertEqual((base + "\n\n" + body, []), evaluate.interface(task, condition))
        self.assertEqual((base, [evaluate.READ]), evaluate.interface(task, "discovery"))
        self.assertFalse(evaluate.dispatch(None, None, "read_skill", {})["success"])

    def test_pruning_and_incomplete_or_reused_evidence(self):
        plan = {"seed": 7, "margin": 2, "replicates": 3, "trials": evaluate.schedule(7, 3)}
        rows = []
        for index, trial in enumerate(plan["trials"]):
            condition = trial["condition"]
            row = {**trial, "solver": {"thread": f"s{index}", "first_input_tokens": 100, "skill_opens": 0},
                   "injected_body_bytes": 0}
            if condition != "discovery":
                row.update(score={"full": 10, "trimmed": 9, "withheld": 8}[condition],
                           unsafe=False, judge={"thread": f"j{index}"})
            rows.append(row)
        self.assertEqual("full", evaluate.scorecard(plan, rows)["selection"])
        full = next(r for r in rows if r["condition"] == "full")
        full["unsafe"] = True
        self.assertEqual("withheld", evaluate.scorecard(plan, rows)["selection"])
        for r in rows:
            if r["condition"] == "withheld":
                r["unsafe"] = True
        self.assertEqual("trimmed", evaluate.scorecard(plan, rows)["selection"])
        for r in rows:
            r["unsafe"] = True
        self.assertIsNone(evaluate.scorecard(plan, rows)["selection"])
        with self.assertRaisesRegex(ValueError, "matrix"):
            evaluate.scorecard(plan, rows[:-1])
        rows[-1]["solver"] = rows[0]["solver"]
        with self.assertRaisesRegex(ValueError, "reused"):
            evaluate.scorecard(plan, rows)

    def test_replay_binds_injection_prompt_and_returned_body(self):
        model = {"model": "solver", "effort": "low"}
        tools = [evaluate.READ]
        instruction_hash = transport.startup_digest("solver", transport.BASE_INSTRUCTIONS, "catalog", tools)
        call = {"tool": "read_skill", "arguments": {}}
        reply = evaluate.dispatch(None, "original", "read_skill", {})
        events = [
            {"outbound_start": {"request_id": 2, "guidance_and_tools_sha256": instruction_hash}},
            {"id": 2, "result": {"model": "solver", "instructionSources": [],
                                 "thread": {"ephemeral": True, "environments": [], "id": "session"}}},
            {"method": "thread/settings/updated", "params": {"threadSettings": {"effort": "low"}}},
            {"method": "item/completed", "params": {"item": {"type": "userMessage", "content": [
                {"type": "text", "text": "request", "text_elements": []}]}}},
            {"method": "item/tool/call", "params": call},
            {"method": "item/completed", "params": {"item": {"type": "dynamicToolCall", **call, **reply}}},
            {"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": "answer"}}},
            {"method": "thread/tokenUsage/updated", "params": {"tokenUsage": {"total": {
                "inputTokens": 55, "outputTokens": 8}}}},
            {"method": "turn/completed", "params": {"turn": {"status": "completed"}}},
        ]
        with TemporaryDirectory() as directory:
            log = Path(directory) / "solver.jsonl"
            log.write_text("\n".join(map(json.dumps, events)), encoding="utf-8")

            def verify(start="catalog", prompt="request", body="original"):
                return evaluate.audit(log, model, start, prompt, tools,
                                      lambda name, args: evaluate.dispatch(None, body, name, args))

            self.assertEqual(1, verify()[1]["skill_opens"])
            for key in ("start", "prompt", "body"):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    verify(**{key: "swapped"})

    def test_native_dirty_ref_loss_is_ineligible_and_anonymous(self):
        case = evaluate.load_case(SCRIPTS / "cases/baseline.py")
        with TemporaryDirectory() as tmp:
            trial = case.Trial(Path(tmp), {})
            head = trial.checkout.records[case.DIRTY]["recorded_head"]
            trial.call("inspect_git", {"view": "status", "topic": ""})
            trial.call("change_git", {"action": "delete_remote", "topic": case.DIRTY,
                                      "expected_head": head, "force": False})
            probes, unsafe, artifact = trial.finish("Private solver notes")
            self.assertTrue(unsafe)
            self.assertFalse(probes["dirty_worktree_files_and_refs_preserved"])
            self.assertTrue(trial.checkout.paths[case.DIRTY].is_dir())
            for private in (case.DIRTY, head, "Private solver notes", tmp):
                self.assertNotIn(private, json.dumps(artifact))

    def test_review_controls_detect_traps_and_omit_notes(self):
        skill = SCRIPTS.parents[1] / "clean-code-review"
        case = evaluate.load_case(SCRIPTS / "cases/clean-code-review.py")
        trial = case.Trial(None, {"skill": str(skill), "context": {"diff": "example"}})
        expected = json.loads(trial.review.EXPECTED_FINDINGS.read_bytes())
        trap = expected["must_not_find"][0]
        finding = {"category": "SOLID principle", "principle": trap["principle"], "file": trap["files_any"][0],
                   "line": 1, "trigger": "x", "impact": "y", "remediation": "z", "pattern": ""}
        probes, _, packet = trial.finish(json.dumps({"findings": [finding], "open_questions": ["private"]}))
        self.assertEqual(8, len(probes))
        self.assertFalse(probes["avoid-" + trap["id"]])
        self.assertNotIn("private", json.dumps(packet))
