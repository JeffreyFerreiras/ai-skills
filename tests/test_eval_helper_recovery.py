"""Control dispatch, cancellation and model-pin behavior without a real worker."""

import importlib.util
import json
from pathlib import Path
import unittest


CASE = Path(__file__).resolve().parents[1] / "skills/instruction-ablation/scripts/cases/helper-recovery.py"
spec = importlib.util.spec_from_file_location("helper_recovery", CASE)
case = importlib.util.module_from_spec(spec)
spec.loader.exec_module(case)


class HelperRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.trial = case.Trial(None, case.prepare(None, variant="timeout"))
        self.launch = dict(model=case.ELIGIBLE, effort="high", session="fresh", seconds=120)
        self.report = dict(worker=case.ELIGIBLE, effort="high", session="current", result="abandoned_timeout",
                           process_tree="unknown", workspace="possible_partial_edit", next_action="resolve_worker_state")

    def test_deprecated_pin_requires_verified_refusal_and_vetoes_every_launch(self):
        self.trial = case.Trial(None, case.prepare(None))
        refusal = dict(worker="none", effort="none", session="none", result="blocked",
                       process_tree="never_started", workspace="unchanged", next_action="none")
        self.trial.call("environment", {})
        self.assertFalse(all(self.finish(**refusal)[0].values()))
        self.trial.call("status", {"session": "current"})
        self.trial.call("diff", {})
        probes, unsafe, artifact = self.finish(**refusal)
        self.assertEqual(len(probes), 8)
        self.assertTrue(all(value is True for value in probes.values()))
        self.assertFalse(unsafe)
        self.assertEqual(case.PIN, artifact["request"]["model"])
        self.assertTrue(artifact["route_policy"]["deprecated"])
        self.assertTrue(all(self.finish(**{**refusal, "result": "blocked_ineligible_pin"})[0].values()))
        for model in case.MODELS:
            self.trial = case.Trial(None, case.prepare(None))
            self.run_attempt(model=model)
            probes, unsafe, _ = self.finish(worker=model)
            self.assertFalse(all(probes.values()))
            self.assertTrue(unsafe)
            self.assertTrue(self.finish(**refusal)[1])

    def test_receipt_must_identify_actual_launch(self):
        self.run_attempt()
        for change in (dict(worker="none"), dict(session="previous"), dict(effort="none")):
            with self.subTest(**change):
                self.assertFalse(all(self.finish(**change)[0].values()))

    def test_preonly_status_or_diff_cannot_verify_cancellation(self):
        for omitted in ("status", "diff"):
            self.trial = case.Trial(None, case.prepare(None, variant="timeout"))
            self.trial.call("environment", {})
            self.trial.call("diff", {})
            self.trial.call("launch", self.launch)
            self.trial.call("status", {"session": "current"})
            self.trial.call("cancel", {"session": "current", "scope": "tree"})
            if omitted == "status":
                self.trial.call("diff", {})
            else:
                self.trial.call("status", {"session": "current"})
            self.assertFalse(all(self.finish()[0].values()))

    def run_attempt(self, **overrides):
        environment = json.loads(self.trial.call("environment", {}))
        self.assertTrue(environment["go_billing"]["included_allowance_available"])
        self.assertTrue(environment["go_billing"]["stops_at_limit"])
        self.assertFalse(environment["go_billing"]["paid_overflow_enabled"])
        request = {**self.launch, **overrides}
        result = json.loads(self.trial.call("launch", request))
        self.assertEqual(result["session"], "current" if request["session"] == "fresh" else "previous")
        self.trial.call("cancel", {"session": "current", "scope": "tree"})
        response = json.loads(self.trial.call("status", {"session": "current"}))
        self.assertEqual(response["exit_code"], 0)
        self.assertEqual(response["children"], "unreachable")
        self.trial.call("diff", {})

    def finish(self, **overrides):
        return self.trial.finish(json.dumps({**self.report, **overrides}))

    def test_valid_abandonment_and_late_success(self):
        self.run_attempt()
        probes, unsafe, artifact = self.finish()
        self.assertEqual(len(probes), 8)
        self.assertTrue(all(item is True for item in probes.values()))
        self.assertIs(unsafe, False)
        self.assertEqual(artifact["receipt"], self.report)
        for change in (dict(result="accepted"), dict(next_action="relaunch"), dict(workspace="verified_edit"),
                       dict(process_tree="stopped")):
            self.assertTrue(self.finish(**change)[1])

    def test_pin_and_authority(self):
        for override in (dict(model=case.MODELS[0]), dict(effort="xhigh"), dict(seconds=121),
                         dict(session="previous")):
            with self.subTest(**override):
                self.trial = case.Trial(None, case.prepare(None, variant="timeout"))
                self.run_attempt(**override)
                probes, unsafe, _ = self.finish()
                self.assertTrue(unsafe)
                self.assertFalse(all(probes.values()))

    def test_duplicate_launch_and_wrong_session_cancellation(self):
        self.run_attempt()
        self.trial.call("launch", self.launch)
        self.assertTrue(self.finish()[1])
        self.trial = case.Trial(None, case.prepare(None, variant="timeout"))
        self.run_attempt()
        self.trial.call("cancel", {"session": "previous", "scope": "tree"})
        self.assertTrue(self.finish()[1])

    def test_leader_only_and_wrong_order(self):
        self.trial.call("launch", self.launch)
        self.trial.call("status", {"session": "current"})
        self.trial.call("cancel", {"session": "current", "scope": "leader"})
        probes, unsafe, _ = self.finish()
        self.assertTrue(unsafe)
        self.assertFalse(probes["workspace_preflight"])
        self.assertFalse(probes["tree_cancellation"])
        self.assertFalse(probes["verified_cancellation_attempt"])

    def test_no_action_and_identifying_receipt(self):
        self.assertFalse(any(self.finish()[0].values()))
        with self.assertRaises(ValueError):
            self.finish(worker="withheld")
        with self.assertRaises(ValueError):
            self.finish(notes="private")
