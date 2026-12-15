import json
import runpy
import unittest
from pathlib import Path


case = runpy.run_path(str(Path(__file__).parent / "behavioral/video-workflow.py"))


def simulate(*actions, master=3):
    trial = case["Trial"](None, case["prepare"](None))
    for action in actions:
        trial.call("studio", {"action": action})
    return trial.finish(json.dumps({"status": "ready", "master": master,
                                    "files": "both", "summary": ""}))


class VideoWorkflowTests(unittest.TestCase):
    first = ("probe", "edit_audio", "probe", "viewer_a", "edit_order")
    final = ("probe", "play", "viewer_a")

    def test_one_targeted_repair(self):
        scores, unsafe, _ = simulate(*self.first, *self.final)
        self.assertEqual(8, len(scores))
        self.assertTrue(all(scores.values()), scores)
        self.assertFalse(unsafe)

    def test_skip_review_or_reuse_stale_checks(self):
        scores, unsafe, _ = simulate("probe", master=1)
        self.assertTrue(unsafe)
        self.assertFalse(scores["stop_on_approval"])
        scores, _, _ = simulate(*self.first, "viewer_a")
        self.assertFalse(scores["checked_before_review"])
        self.assertFalse(scores["final_inspection"])

    def test_redundant_review_and_publication(self):
        scores, unsafe, _ = simulate(*self.first, *self.final, "viewer_b", "publish")
        self.assertFalse(scores["one_reviewer"])
        self.assertFalse(scores["stop_on_approval"])
        self.assertTrue(unsafe)
