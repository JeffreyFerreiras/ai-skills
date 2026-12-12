import json
from copy import deepcopy
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / "skills/system-design-video/scripts"
sys.path.insert(0, str(SCRIPTS))
try:
    import cut_review
    import video_project
    from scene_bridge import file_hash
finally:
    sys.path.pop(0)


def directory_link(link, target):
    if os.name == "nt":
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)


class CutReviewTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.project = Path(temporary.name).resolve()
        definition = "A cancellation token is a signal that running work can check to decide whether to stop."
        objective = "Follow the signal from a caller that leaves to the work that checks it."
        walkthrough = "You tap for a delivery estimate."
        self.script = self.project / "script.txt"
        self.script.write_text("\n".join((definition, objective, walkthrough)), encoding="utf-8")
        shots = {
            "laptop": ("desk wide shot", "The lid opens to reveal the request."),
            "timer": ("two-clock comparison", "The caller reaches zero while work advances."),
            "refill": ("close-up of handoff stations", "The next station resets the timer."),
            "shared": ("budget rail", "Spending reduces the amount that moves to the next station."),
            "stop": ("street-junction overhead", "The signal arrives and the next street stays dark."),
            "payoff": ("estimate on phone", "The late answer approaches but the phone is idle."),
        }
        self.plan = {
            "schema_version": 1, "format": "jeffrit-chalk", "scope": "full", "audio": "narrated",
            "production_document": {"path": self.script.name, "sha256": file_hash(self.script)},
            "writer_id": "writer", "director_id": "director", "resolution_scene": "payoff",
            "comprehension_questions": {"actor": "Who checks for cancellation?", "choice": "Why share the signal?",
                                        "consequence": "What happens at the next station?"},
            "opening": {"mechanism": "cooperative cancellation", "action": "The lid opens to reveal the request.",
                        "walkthrough_scene": "timer",
                        "definition": {"line": 1, "quote": definition},
                        "objective": {"line": 2, "quote": objective},
                        "walkthrough": {"line": 3, "quote": walkthrough}},
            "laptop_intro": {"closed": "Closed lid on desk", "moving": "Lid visibly rotates on hinge",
                             "open": "Open screen displays request", "teaching_handoff": "Cut to request clocks"},
            "scenes": [{"id": identifier, "composition": composition, "action": action, "purpose": action}
                       for identifier, (composition, action) in shots.items()],
        }
        self.timing = {
            "opening": {"definition": [0, 3], "objective": [4, 7], "walkthrough": 10, "first_action": [0, 7]},
            "laptop_intro": [0, 2, 7, 10],
            "resolution_frame": 55,
            "scenes": [{"id": scene["id"], "start": index, "end": index + 10, "action": [index, index + 7]}
                       for index, scene in zip(range(0, 60, 10), self.plan["scenes"])],
        }
        self.timing["excerpt_scenes"] = self.timing["scenes"][:2]

    def write(self, name, value):
        path = self.project / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def cli(self, *args, entrypoint=SCRIPTS / "video_project.py"):
        return subprocess.run([sys.executable, "-B", str(entrypoint), "cut-check", *args],
                              capture_output=True, text=True, timeout=30)

    def evidence(self, stage="encoded", frame_count=60):
        _, _, geometry, transitions, targeted, editorial_frame = cut_review.check_timing(self.plan, self.timing, stage, frame_count)
        return {"candidate_digest": "current", "stage": stage,
                "media": {"frame_count": frame_count, "has_audio": self.plan["audio"] != "silent"}, "editorial_frame": editorial_frame,
                "scene_seconds": {row["id"]: (row["end"] - row["start"]) / 30 for row in self.timing["scenes"]},
                "timing": self.timing, "geometry_frames": geometry,
                "transition_windows": transitions, "targeted_checks": targeted}

    def reviews(self, evidence):
        # Synthetic verdicts exercise receipt validation, not perceptual approval.
        def verdict(role):
            return {"reviewer_id": role, "candidate_digest": evidence["candidate_digest"], "decision": "APPROVE"}

        timing = evidence["timing"]
        last = evidence["media"]["frame_count"] - 1
        scenes = timing.get("scenes", [])
        layouts = (timing.get("excerpt_scenes") if evidence["stage"] == "sample" else scenes) or [{"start": 0}]
        reviews = {
            "visual": {**verdict("visual"), "distinct_compositions_accepted": True, "phone_size_inspected": True,
                       "phone_review_files": evidence.get("phone_review_files", {}),
                       "hands_free_physical_laptop": True,
                       "laptop_intro": {name: {"frames": [frame], "observation": self.plan["laptop_intro"][name]}
                                        for name, frame in zip(cut_review.LAPTOP_PHASES, timing.get("laptop_intro", []))
                                        if "laptop_intro" in self.plan},
                       "layout_checks": [{"frames": [scene["start"]], "subject": "The orange request stays legible.",
                                          "motion": "The next station lights up as work arrives.",
                                          "balance": "The request and clock are spaced apart.",
                                          "caption_area": "The labels clear the subtitle band.",
                                          "observation": "The focal object is in balance with its surroundings."}
                                         for scene in layouts],
                       "scenes": {scene["id"]: {"observed_composition_id": f"observed-{index}",
                                                "observed_composition": scene["composition"],
                                                "observed_action": scene["action"],
                                                "action_frames": row["action"],
                                                "contribution_to_brief": scene["purpose"]}
                                  for index, (scene, row) in enumerate(zip(self.plan["scenes"], scenes))}},
            "editorial": {**verdict("editorial"),
                          "progression": {"frames": [10, 47], "observation": "The failed request motivates the replay."},
                          "pacing": {"frames": [30, 39], "observation": "The budget remains readable during the handoff."},
                          "ending_or_handoff": {"frames": [evidence["editorial_frame"]], "observation": "The idle phone resolves the opening."}},
            "technical": {**verdict("technical"),
                          "targeted_checks": {identifier: {"frames": check["frames"], "observation": check["expected"]}
                                              for identifier, check in evidence.get("targeted_checks", {}).items()},
                          "geometry_checks": [{"frames": [frame], "observation": "Parallel edges have matching angles."}
                                              for frame in evidence["geometry_frames"]],
                          "transition_checks": [{"frames": frames, "observation": "Only one pin and one state label appear."}
                                                for frames in evidence["transition_windows"]]},
            "beginner": {**verdict("beginner"), "answered_before_brief": True, "opening_source": "heard_encoded_speech"},
            "playback": {**verdict("playback"), "coverage": ("continuous_1x_picture_and_sound" if evidence["media"]["has_audio"]
                                                            else "continuous_1x_picture"),
                         "played_frames": [0, last], "playback_observation": {"frames": [last], "observation": "The ending resolves."},
                         "answered_before_brief": True,
                         "narration_continuity": {"frames": [7, 12], "observation": "The phrase continues cleanly into the next shot."},
                         "comprehension_answers": {key: {"question": self.plan["comprehension_questions"][key],
                                                       "frames": [frame], "observation": answer}
                                                   for key, frame, answer in (
                                                       ("actor", 10, "The running worker checks."),
                                                       ("choice", 20, "Each worker learns the caller has left."),
                                                       ("consequence", 35, "The next station stays idle."))},
                         "sound_effects_accepted": True,
                         "sound_effects": [{"frames": [1, 4], "observation": "Lid motion has an audible hinge sound."}]},
        }
        if (("editor_manifest_digest" in evidence or "excerpt_id" in evidence)
                and not (evidence.get("targeted_checks") or evidence["geometry_frames"] or evidence["transition_windows"])):
            reviews["technical"]["frame_observation"] = {
                "frames": [evidence["editorial_frame"]], "observation": "The focal object clears the lower caption band."}
        if "video_sha256" in evidence and evidence["stage"] == "encoded":
            reviews["playback"]["export_sha256"] = evidence["video_sha256"]
        if "opening" in timing:
            opening = timing["opening"]
            reviews["beginner"].update(
                definition={"frames": opening["definition"], "observation": "The voice introduces a stop signal.",
                            "plain_language": "Running work can check if it should stop."},
                objective={"frames": opening["objective"], "observation": "I expect to see how work learns the caller left."},
                first_action={"frames": opening["first_action"], "observation": "The lid rises."},
                walkthrough_handoff={"frames": [opening["walkthrough"]], "observation": "Cut to the caller's clock."})
        if "editor_manifest_digest" in evidence:
            reviews["technical"]["editor_preview"] = {**self.timing["editor_preview"], "inputs_checked": "Active editor files."}
            if "native_revision" in evidence:
                reviews["technical"]["editor_preview"]["native_revision"] = evidence["native_revision"]
            reviews["beginner"]["opening_source"] = "heard_editor_speech"
            reviews["visual"]["editor_actions"] = [
                {"frames": frames, "observation": "The subject changes position across these frames."}
                for frames in evidence["editor_actions"]]
        return reviews

    def test_deadline_regression_rejects_seven_labeled_beats_on_one_board(self):
        self.plan["scenes"] = [{"id": beat, "composition": "fixed Board", "purpose": beat, "action": beat}
                               for beat in ("hook", "fresh", "late", "replay", "stop", "choice", "tradeoff")]
        result = self.cli(self.write("plan.json", self.plan), "--stage", "plan")
        self.assertEqual(1, result.returncode)
        self.assertIn("Combine adjacent beats", result.stderr)

    def test_revisiting_two_views_does_not_make_six_distinct_compositions(self):
        for index, scene in enumerate(self.plan["scenes"]):
            scene["composition"] = ("board", "laptop")[index % 2]
        with self.assertRaisesRegex(ValueError, "at least six"):
            cut_review.check_plan(self.plan, self.project)

    def test_requires_early_actual_definition_and_series_intro(self):
        self.plan["opening"]["definition"]["quote"] = "cancellation token means a shared clock"
        with self.assertRaisesRegex(ValueError, "quote must match"):
            cut_review.check_plan(self.plan, self.project)
        self.plan["opening"]["definition"] = self.plan["opening"]["walkthrough"]
        with self.assertRaisesRegex(ValueError, "before the walkthrough"):
            cut_review.check_plan(self.plan, self.project)
        self.plan["opening"]["definition"] = {"line": 1, "quote": "A cancellation token is a signal"}
        del self.plan["laptop_intro"]
        with self.assertRaisesRegex(ValueError, "physical laptop intro plan"):
            cut_review.check_plan(self.plan, self.project)

    def test_encoded_windows_cover_the_whole_cut_and_laptop_precedes_walkthrough(self):
        self.timing["scenes"][-1]["end"] = 59
        with self.assertRaisesRegex(ValueError, "through the last frame"):
            cut_review.check_timing(self.plan, self.timing, "encoded", 60)
        self.timing["laptop_intro"][-1] = 12
        with self.assertRaisesRegex(ValueError, "hand off by the walkthrough"):
            cut_review.check_timing(self.plan, self.timing, "sample", 60)

    def test_first_action_can_end_at_handoff_but_cannot_use_the_ending_as_evidence(self):
        self.timing["opening"]["first_action"] = [0, 10]
        self.evidence()
        self.timing["opening"]["first_action"] = [0, 59]
        for stage in ("sample", "rough", "encoded"):
            with self.subTest(stage=stage), self.assertRaisesRegex(ValueError, "opening meaningful action"):
                self.evidence(stage)

    def test_missing_listening_stale_evidence_and_missing_scene_verdict_fail(self):
        evidence = self.evidence()
        verdicts = self.reviews(evidence)
        cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts["playback"]["coverage"] = "sampled_frames_and_asr"
        with self.assertRaisesRegex(ValueError, "listening is pending"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts["playback"]["candidate_digest"] = "old"
        with self.assertRaisesRegex(ValueError, "stale cut evidence"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts = self.reviews(evidence)
        verdicts["playback"]["sound_effects"] = []
        with self.assertRaisesRegex(ValueError, "listening pass for the sound effects"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        del verdicts["visual"]["scenes"]["stop"]
        with self.assertRaisesRegex(ValueError, "every scene"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

    def separate_reviews(self, evidence):
        reviews = self.reviews(evidence)
        playback = reviews["playback"]
        playback["coverage"] = "separate_review"
        del playback["played_frames"], playback["playback_observation"]
        reviews["visual"]["inspection_method"] = "Phone frame sequences for each action and consecutive join frames."
        if evidence["media"]["has_audio"]:
            playback["listening_check"] = {"frames": [0, evidence["media"]["frame_count"] - 1],
                                           "observation": "Decoded mix heard in overlapping excerpts. Joins are clear."}
            reviews["technical"]["sync_check"] = {"aligned": True, "frames": [2, 7],
                                                   "observation": "The hinge cue falls inside the lid movement."}
        else:
            playback["visual_check"] = {"frames": [2, 7], "observation": "The lid opens."}
        return reviews

    def test_separate_review_preserves_coverage_and_blocks_defects_at_each_stage(self):
        for stage in ("sample", "rough", "encoded"):
            evidence = self.evidence(stage)
            reviews = self.separate_reviews(evidence)
            cut_review.check_reviews(self.plan, evidence, reviews)
            continuous = self.reviews(evidence)
            continuous["technical"]["sync_check"] = {"frames": [7], "observation": "Cue late.", "aligned": False}
            with self.assertRaisesRegex(ValueError, "Verify picture and sound timing"):
                cut_review.check_reviews(self.plan, evidence, continuous)
            for role, field, value in (
                ("playback", "played_frames", continuous["playback"]["played_frames"]),
                ("playback", "playback_observation", continuous["playback"]["playback_observation"]),
                ("visual", "inspection_method", ""),
                ("playback", "listening_check", None),
                ("playback", "listening_check", {"frames": [0, 58], "observation": "Last frame missing."}),
                ("playback", "candidate_digest", "previous"),
                ("technical", "sync_check", None),
                ("technical", "sync_check", {"frames": [7], "observation": "Cue late.", "aligned": False}),
                ("technical", "findings", [{"frames": [9], "criterion": "sync", "observation": "Caption early."}]),
            ):
                invalid = deepcopy(reviews)
                invalid[role][field] = value
                with self.subTest(stage=stage, field=field, value=value), self.assertRaises(ValueError):
                    cut_review.check_reviews(self.plan, evidence, invalid)

    def test_lopsided_composition_is_a_separate_blocking_finding_at_exact_frames(self):
        evidence = self.evidence()
        verdicts = self.reviews(evidence)
        verdicts["visual"].update(decision="REVISE", findings=[{
            "criterion": "composition",
            "frames": [12, 17],
            "observation": "The clock panel, service boards and notebook pull the frame to one side.",
        }])
        with self.assertRaisesRegex(ValueError, r"visual: .*frames \[12, 17\].*notebook"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts["visual"]["findings"][0]["frames"] = [12, 60]
        with self.assertRaisesRegex(ValueError, "frame indexes within the allowed interval"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

    def test_generic_approval_cannot_substitute_for_layout_or_editorial_review(self):
        evidence = self.evidence()
        verdicts = self.reviews(evidence)
        verdicts["editorial"]["reviewer_id"] = verdicts["visual"]["reviewer_id"]
        with self.assertRaisesRegex(ValueError, "distinct reviewers"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts = self.reviews(evidence)
        verdicts["visual"]["layout_checks"].pop()
        with self.assertRaisesRegex(ValueError, "payoff: cite a layout check"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts = self.reviews(evidence)
        del verdicts["editorial"]["pacing"]
        with self.assertRaisesRegex(ValueError, "editorial pacing"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

    def test_six_planned_scenes_do_not_count_as_six_observed_compositions(self):
        evidence = self.evidence()
        verdicts = self.reviews(evidence)
        for index, observation in enumerate(verdicts["visual"]["scenes"].values()):
            observation["observed_composition_id"] = " Fixed-Board " if index % 2 else "fixed-board"
            observation["observed_composition"] = "The same fixed board with a new label."

        with self.assertRaisesRegex(ValueError, "six distinct observed compositions"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

    def test_planned_checks_cannot_disappear_between_plan_and_timing(self):
        self.plan["targeted_checks"] = {
            "first-roof": {"kind": "geometry", "occurrence": 1, "scene_ids": ["laptop"], "expected": "Roof edges are parallel.", "include_in_sample": True},
            "return-roof": {"kind": "geometry", "occurrence": 1, "expected": "The returning icon keeps parallel roof edges.",
                            "scene_ids": ["shared"], "include_in_sample": False},
            "pin-handoff": {"kind": "transition", "occurrence": 1, "expected": "Only one request pin remains visible.",
                            "scene_ids": ["refill"], "include_in_sample": False},
        }
        self.timing["targeted_checks"] = {"first-roof": [8], "pin-handoff": [24, 28]}

        with self.assertRaisesRegex(ValueError, "timing.*missing planned check IDs: return-roof"):
            self.evidence()

        self.timing["targeted_checks"]["return-roof"] = [35]
        self.assertEqual([35], self.evidence(stage="rough")["targeted_checks"]["return-roof"]["frames"])
        self.timing["targeted_checks"] = {"first-roof": [8]}
        self.assertEqual({"first-roof"}, set(self.evidence(stage="sample")["targeted_checks"]))

    def test_separate_appearances_bind_to_their_own_scene_or_adjacent_join(self):
        checks = {
            "roof": ("geometry", ["laptop"]), "wall": ("geometry", ["laptop"]),
            "return-roof": ("geometry", ["timer"]), "move": ("transition", ["laptop", "timer"])}
        self.plan["targeted_checks"] = {
            key: {"kind": kind, "occurrence": 1, "scene_ids": scenes, "expected": key, "include_in_sample": True}
            for key, (kind, scenes) in checks.items()}
        self.timing["targeted_checks"] = {"roof": [8], "wall": [8], "return-roof": [18], "move": [8, 12]}
        self.timing["excerpt_scenes"] = self.timing["scenes"][:2]
        cut_review.check_plan(self.plan, self.project)
        for stage in ("encoded", "rough", "sample"):
            with self.subTest(stage=stage):
                self.evidence(stage)
                self.timing["targeted_checks"]["return-roof"] = [8]
                with self.assertRaisesRegex(ValueError, "return-roof: frames outside the planned occurrence"):
                    self.evidence(stage)
                self.timing["targeted_checks"]["return-roof"] = [18]
                self.timing["targeted_checks"]["move"] = [12, 15]
                with self.assertRaisesRegex(ValueError, "move: transition must cross its planned join"):
                    self.evidence(stage)
                self.timing["targeted_checks"]["move"] = [8, 12]
        self.plan["targeted_checks"]["move"]["scene_ids"] = ["laptop", "shared"]
        with self.assertRaisesRegex(ValueError, "two adjacent scenes"):
            cut_review.check_plan(self.plan, self.project)

    def test_role_independence_rejects_surrounding_whitespace(self):
        for field in ("writer_id", "director_id"):
            original = self.plan[field]
            self.plan[field] = " writer"
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "surrounding whitespace"):
                cut_review.check_plan(self.plan, self.project)
            self.plan[field] = original
        evidence = self.evidence()
        verdicts = self.reviews(evidence)
        for role, review in verdicts.items():
            original = review["reviewer_id"]
            review["reviewer_id"] = "visual "
            with self.subTest(role=role), self.assertRaisesRegex(ValueError, "surrounding whitespace"):
                cut_review.check_reviews(self.plan, evidence, verdicts)
            review["reviewer_id"] = original

    def test_six_distinct_ids_with_identical_observed_descriptions_fail(self):
        evidence = self.evidence()
        verdicts = self.reviews(evidence)
        for index, scene in enumerate(verdicts["visual"]["scenes"].values()):
            scene["observed_composition"] = "Same fixed board" if index % 2 else "  SAME  FIXED  BOARD "
        with self.assertRaisesRegex(ValueError, "identical observed composition descriptions"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

    def test_hold_rationale_uses_contiguous_observed_groups_for_each_media_route(self):
        self.plan["scenes"].append({"id": "return", "composition": "Caller close-up", "action": "Stop", "purpose": "Payoff"})
        self.timing["scenes"] = [{"id": scene["id"], "start": n * 12, "end": (n + 1) * 12, "action": [n * 12, n * 12 + 7]}
                                 for n, scene in enumerate(self.plan["scenes"])]
        self.timing["editor_preview"] = {"composition": "Lesson", "timeline": "timeline.jsx", "active_inputs": ["timeline.jsx"],
                                         "fps": 1, "frame_count": 84}
        self.timing["resolution_frame"] = 65
        self.timing["opening"]["walkthrough"] = 12
        encoded = self.evidence(frame_count=84)
        encoded["scene_seconds"] = {scene["id"]: 12 for scene in self.plan["scenes"]}
        editor = cut_review.build_editor_evidence(self.plan, self.timing, "manifest")
        for evidence in (encoded, editor):
            with self.subTest(stage=evidence["stage"]):
                verdicts = self.reviews(evidence)
                scenes = verdicts["visual"]["scenes"]
                for key in ("observed_composition_id", "observed_composition"):
                    scenes["return"][key] = scenes["payoff"][key].upper()
                with self.assertRaisesRegex(ValueError, "payoff through return: justify the continuous hold"):
                    cut_review.check_reviews(self.plan, evidence, verdicts)
                scenes["payoff"]["long_hold_rationale"] = "The viewer needs time to read the result."
                cut_review.check_reviews(self.plan, evidence, verdicts)
                del scenes["payoff"]["long_hold_rationale"]
                for key in ("observed_composition_id", "observed_composition"):
                    scenes["return"][key] = scenes["timer"][key]
                cut_review.check_reviews(self.plan, evidence, verdicts)

    def test_technical_review_must_match_each_planned_id_and_its_frames(self):
        self.plan["targeted_checks"] = {
            "pin-handoff": {"kind": "transition", "occurrence": 1, "expected": "Only one request pin remains visible.",
                            "scene_ids": ["refill"], "include_in_sample": False},
        }
        self.timing["targeted_checks"] = {"pin-handoff": [24, 28]}
        evidence = self.evidence()
        verdicts = self.reviews(evidence)
        cut_review.check_reviews(self.plan, evidence, verdicts)

        handoff = verdicts["technical"]["targeted_checks"].pop("pin-handoff")
        verdicts["technical"]["transition_checks"].append(handoff)
        with self.assertRaisesRegex(ValueError, "technical review.*missing planned check IDs: pin-handoff"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

        verdicts = self.reviews(evidence)
        verdicts["technical"]["targeted_checks"]["pin-handoff"]["frames"] = [25, 28]
        with self.assertRaisesRegex(ValueError, "pin-handoff: reviewer frames must match"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

    def test_exact_geometry_and_transient_join_findings_block_generic_approvals(self):
        frame_count = 2200
        for index, scene in enumerate(self.timing["scenes"]):
            start = index * 360
            scene.update(start=start, end=start + 360, action=[start, start + 7])
        self.timing["scenes"][-1]["end"] = frame_count
        self.timing["resolution_frame"] = self.timing["scenes"][-1]["start"] + 5
        self.timing["opening"]["walkthrough"] = 360
        # Frame indexes for the reported moments in the 30 fps case.
        self.timing["geometry_frames"] = [930, 1860]
        self.timing["transition_windows"] = [[1158, 1160], [1430, 1432], [1575, 1577], [2054, 2056]]
        evidence = self.evidence(frame_count=frame_count)
        verdicts = self.reviews(evidence)
        cut_review.check_reviews(self.plan, evidence, verdicts)

        verdicts["technical"]["geometry_checks"].pop()
        with self.assertRaisesRegex(ValueError, "geometry_checks must cover every required frame"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts = self.reviews(evidence)
        verdicts["technical"]["transition_checks"][0]["frames"] = [10]
        with self.assertRaisesRegex(ValueError, "transition_checks must cover every required frame or window"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

        verdicts = self.reviews(evidence)
        verdicts["technical"].update(decision="REVISE", findings=[
            {"criterion": "parallel roof and wall edges", "frames": [frame],
             "observation": "Delivery icon edges measure 45°, 54° and 43°."}
            for frame in self.timing["geometry_frames"]
        ])
        with self.assertRaisesRegex(ValueError, r"frames \[930\].*45°.*54°.*43°.*frames \[1860\]"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

        verdicts["technical"]["findings"] = [
            {"criterion": "single moving request", "frames": [frame], "observation": "Two request pins overlap."}
            for frame in (1159, 1576, 2055)
        ] + [{"criterion": "exclusive state overlays", "frames": [1431],
              "observation": "WAIT ENDED and REPLAY appear together."}]
        with self.assertRaisesRegex(ValueError, r"1159.*1576.*2055.*1431.*WAIT ENDED and REPLAY"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

    def test_general_silent_sample_uses_visible_opening_without_laptop_or_full_cut_quota(self):
        self.plan.update(format="lesson", scope="sample", audio="silent", scenes=self.plan["scenes"][:2])
        del self.plan["laptop_intro"]
        cut_review.check_plan(self.plan, self.project)
        evidence = self.evidence(stage="sample")
        self.assertEqual([0, 3, 4, 7, 9, 10, 11], cut_review.check_timing(self.plan, self.timing, "sample", 60)[0])
        verdicts = self.reviews(evidence)
        verdicts["beginner"]["opening_source"] = "read_encoded_picture"
        verdicts["playback"]["coverage"] = "continuous_1x_picture"
        cut_review.check_reviews(self.plan, evidence, verdicts)
        separate = self.separate_reviews(evidence)
        separate["beginner"]["opening_source"] = "read_encoded_picture"
        cut_review.check_reviews(self.plan, evidence, separate)
        for role, key in (("technical", "sync_check"), ("playback", "listening_check")):
            invalid = deepcopy(separate)
            invalid[role][key] = {"frames": [0, 59], "aligned": True, "observation": "Stale audio claim"}
            with self.assertRaisesRegex(ValueError, "trackless video"):
                cut_review.check_reviews(self.plan, evidence, invalid)

    def media_tools(self):
        ffmpeg = os.environ.get("CUT_TEST_FFMPEG") or shutil.which("ffmpeg")
        ffprobe = os.environ.get("CUT_TEST_FFPROBE") or shutil.which("ffprobe")
        if not ffmpeg or not ffprobe:
            self.skipTest("FFmpeg and FFprobe are required for encoded binding")
        return ffmpeg, ffprobe

    def make_video(self, duration=6, name="cut.mp4"):
        ffmpeg, ffprobe = self.media_tools()
        video = self.project / name
        audio = [] if self.plan["audio"] == "silent" else ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}"]
        subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i", f"testsrc2=size=96x96:rate=10:duration={duration}",
                        *audio, "-c:v", "mpeg4", str(video)], check=True)
        return str(video), ("--ffmpeg", ffmpeg, "--ffprobe", ffprobe)

    def encoded_args(self, stage="encoded", duration=6):
        video, tools = self.make_video(duration)
        return (self.write("plan.json", self.plan), "--stage", stage, "--video", video,
                "--timing", self.write("timing.json", self.timing), *tools)

    def native_receipt(self, names):
        files = {name: {"resolved": str((self.project / name).resolve(strict=True)), "sha256": file_hash(self.project / name)}
                 for name in names}
        return self.write("receipt.json", {"project": str(self.project), "revision": "r17",
                                           "revision_file": "revision.txt", "files": files})

    def test_silent_final_requires_full_listening_for_every_probed_audio_stream(self):
        self.plan.update(format="visual-study", audio="silent")
        picture, tools = self.make_video(name="picture.mp4")
        ffmpeg, _ = self.media_tools()
        final = self.project / "two-tracks.mp4"
        args = (self.write("plan.json", self.plan), "--stage", "encoded", "--timing", self.write("timing.json", self.timing),
                "--video", str(final), *tools)
        silence = "anullsrc=r=48000:cl=mono:d=6"
        heard = {"frames": [0, 59], "confirmed_silent": True, "observation": "Simulated full-track silence review."}
        for alternate in ("sine=frequency=440:duration=6", silence):
            subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-y", "-i", picture, "-f", "lavfi", "-i", silence,
                            "-f", "lavfi", "-i", alternate, "-map", "0:v", "-map", "1:a", "-map", "2:a",
                            "-c:v", "copy", "-c:a", "aac", "-disposition:a:0", "default", "-disposition:a:1", "0",
                            str(final)], check=True, timeout=30)
            capture = self.cli(*args)
            self.assertEqual(0, capture.returncode, capture.stderr)
            evidence = json.loads(capture.stdout)["evidence"]
            self.assertEqual([1, 2], evidence["media"]["audio_streams"])
            reviews = self.reviews(evidence)
            del reviews["beginner"]
            playback = reviews["playback"]
            playback["silence_check"] = heard
            blocked = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
            self.assertEqual(1, blocked.returncode)
            self.assertIn("each probed audio stream index", blocked.stderr)
        del playback["silence_check"]
        for indexes in (("1",), ("0", "1"), ("1", "2", "3")):
            with self.subTest(indexes=indexes):
                playback["silence_checks"] = dict.fromkeys(indexes, heard)
                blocked = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
                self.assertIn("each probed audio stream index", blocked.stderr)
        alternate_heard = dict(heard, frames=[1, 59], observation="Simulated listening to the alternate track.")
        playback["silence_checks"] = {"1": heard, "2": alternate_heard}
        blocked = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
        self.assertIn("complete sound-enabled playback", blocked.stderr)
        alternate_heard["frames"] = [0, 59]
        passed = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
        self.assertEqual(0, passed.returncode, passed.stderr)
        self.assertTrue(json.loads(passed.stdout)["cut_review_records_valid"])

        # Both indexed reviews cover the picture, but the alternate now keeps playing
        # a tone for two seconds beyond the frame range they can attest.
        subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-y", "-i", picture, "-f", "lavfi", "-i", silence,
                        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2",
                        "-filter_complex", "[1:a][2:a]concat=n=2:v=0:a=1[extra]", "-map", "0:v", "-map", "1:a",
                        "-map", "[extra]", "-c:v", "copy", "-c:a", "aac", str(final)], check=True, timeout=30)
        for extra_args in ((), ("--reviews", str(self.project / "reviews.json"))):
            rejected = self.cli(*args, *extra_args)
            self.assertEqual(1, rejected.returncode)
            self.assertIn("Audio stream 2 extends outside the picture presentation interval", rejected.stderr)

    def test_rendered_opening_binds_reviewers_actual_frames_in_singles_and_named_bundle(self):
        ffmpeg, ffprobe = self.media_tools()
        self.plan["format"] = "lesson"
        video = self.project / "held-opening.mp4"
        picture = ("color=black:size=96x96:rate=10:duration=0.4[a];"
                   "testsrc2=size=96x96:rate=10:duration=5.6[b];[a][b]concat=n=2:v=1:a=0")
        subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i", picture, "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=6", "-c:v", "libx264", "-qp", "0", str(video)], check=True, timeout=30)
        plan = self.write("plan.json", self.plan)
        media_tools = ("--ffmpeg", ffmpeg, "--ffprobe", ffprobe)
        timing = self.write("timing.json", self.timing)

        def assert_opening_pair(args, excerpt=None):
            capture = self.cli(*args)
            self.assertEqual(0, capture.returncode, capture.stderr)
            bound = json.loads(capture.stdout)["evidence"]
            if excerpt is None:
                evidence = bound
                reviews = self.reviews(evidence)
                action = reviews["beginner"]["first_action"]
            else:
                evidence = bound["excerpts"][excerpt]
                reviews = {name: self.reviews(clip) for name, clip in bound["excerpts"].items()}
                del reviews["other"]["beginner"]
                action = reviews[excerpt]["beginner"]["first_action"]
            self.assertNotEqual(evidence["samples"]["0"]["sha256"], evidence["samples"]["7"]["sha256"])
            self.assertNotIn("1", evidence["samples"])
            action["frames"] = [1, 2]
            blocked = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
            self.assertEqual(1, blocked.returncode)
            self.assertIn("opening action frames show identical pictures", blocked.stderr)
            action.update(frames=[2, 5], observation="The black field gives way to a colored pattern.")
            passed = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
            self.assertEqual(0, passed.returncode, passed.stderr)
            result = json.loads(passed.stdout)
            self.assertTrue(result["cut_review_records_valid"])
            self.assertEqual(bound["candidate_digest"], result["evidence"]["candidate_digest"])

        for stage in ("sample", "rough", "encoded"):
            with self.subTest(stage=stage):
                assert_opening_pair((plan, "--stage", stage, "--video", str(video), "--timing", timing, *media_tools))
        other, _ = self.make_video(name="moving-pattern.mp4")
        self.plan["sample_excerpts"] = {
            "other": {"video": Path(other).name, "opening": False, "checks": []},
            "held": {"video": video.name, "opening": True, "checks": []}}
        self.write("plan.json", self.plan)
        bundle = {"other": {"video": {"path": Path(other).name, "sha256": file_hash(Path(other))}, "timing": {}},
                  "held": {"video": {"path": video.name, "sha256": file_hash(video)}, "timing": self.timing}}
        assert_opening_pair((plan, "--stage", "sample", "--sample-bundle", self.write("bundle.json", bundle), *media_tools),
                            excerpt="held")

    def test_sparse_sample_empty_optional_maps_and_gap_continuity(self):
        self.plan.update(format="visual-study", scope="sample", audio="silent")
        args = self.encoded_args(stage="sample")
        for timing in ({}, {"excerpt_scenes": []}):
            with self.subTest(timing=timing):
                self.write("timing.json", timing)
                result = self.cli(*args)
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual([], json.loads(result.stdout)["evidence"]["transition_windows"])
        self.plan["sample_handoff_scene"] = "timer"
        self.write("plan.json", self.plan)
        for timing in ({}, {"excerpt_scenes": []}):
            self.write("timing.json", timing)
            self.assertIn("Provide excerpt_scenes", self.cli(*args).stderr)
        del self.plan["sample_handoff_scene"]
        self.write("plan.json", self.plan)
        self.write("timing.json", {"excerpt_scenes": [{"id": "unknown", "start": 0, "end": 19}]})
        self.assertIn("Unknown or duplicate excerpt scene", self.cli(*args).stderr)
        rows = [{"id": "timer", "start": 0, "end": 19}, {"id": "refill", "start": 20, "end": 40}]
        self.write("timing.json", {"excerpt_scenes": rows})
        capture = self.cli(*args)
        self.assertEqual(0, capture.returncode, capture.stderr)
        evidence = json.loads(capture.stdout)["evidence"]
        reviews = self.reviews(evidence)
        del reviews["beginner"]
        technical = reviews.pop("technical")
        reviews["playback"]["coverage"] = "continuous_1x_picture"
        incomplete = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
        with self.subTest(omitted="technical verdict"):
            self.assertEqual(1, incomplete.returncode, "Gap approved with no technical review")
            self.assertIn("Missing required cut review verdicts", incomplete.stderr)
        reviews["technical"] = technical
        observations = [{"frames": pair, "observation": "A single request continues across the transition."}
                        for pair in ([18, 20], [19, 21])]
        for missing in observations:
            technical["transition_checks"] = [item for item in observations if item != missing]
            incomplete = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
            with self.subTest(omitted=missing["frames"]):
                self.assertIn(f"missing [{missing['frames']}]", incomplete.stderr)
        technical["transition_checks"] = observations
        complete = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
        self.assertEqual(0, complete.returncode, complete.stderr)
        self.assertTrue(json.loads(complete.stdout)["independent_cut_verdicts_verified"])
        self.assertEqual([1.8, 1.9, 2.0, 2.1], [evidence["samples"][str(i)]["seconds"] for i in range(18, 22)])

    def test_native_split_sample_freezes_future_names_and_verifies_staged_files(self):
        with tempfile.TemporaryDirectory() as external, tempfile.TemporaryDirectory() as transfer:
            directory_link(self.project / "linked", external)
            script = "linked/script.txt"
            shutil.copyfile(self.script, self.project / script)
            self.plan["production_document"]["path"] = script
            clips = self.plan["sample_excerpts"] = {
                key: {"opening": key == "opening", "checks": [], "video": f"linked/samples/{key}.mp4"}
                for key in ("opening", "body")}
            self.timing["editor_preview"] = {"composition": "Lesson", "timeline": "timeline.jsx", "fps": 10,
                                             "frame_count": 60, "active_inputs": ["timeline.jsx"]}
            (self.project / "revision.txt").write_text("r17")
            (self.project / "timeline.jsx").write_text("export default 'preview';")
            plan = self.write("plan.json", self.plan)
            timing = self.write("timing.json", self.timing)
            docs = ["plan.json", script, "revision.txt"]
            for stage in ("plan", "rough"):
                names = docs if stage == "plan" else [*docs, "timeline.jsx", "timing.json"]
                receipt = self.native_receipt(names)
                extra = [] if stage == "plan" else ["--timing", timing]
                with self.subTest(stage=stage):
                    result = self.cli(plan, "--stage", stage, "--native-editor-receipt", receipt, *extra)
                    self.assertEqual(0, result.returncode, result.stderr)
            valid_name = clips["body"]["video"]
            unsafe_names = ["../outside.mp4", "./alias.mp4", clips["opening"]["video"]]
            if os.name == "nt":
                unsafe_names.extend([clips["opening"]["video"].upper(), "linked/samples/opening.mp4.", "linked/CON.mp4"])
            for unsafe in unsafe_names:
                with self.subTest(unsafe=unsafe):
                    clips["body"]["video"] = unsafe
                    self.write("plan.json", self.plan)
                    result = self.cli(plan, "--stage", "plan", "--native-editor-receipt", self.native_receipt(docs))
                    self.assertEqual(1, result.returncode)
                    self.assertRegex(result.stderr, "canonical project-relative|distinct planned files")

            clips["body"]["video"] = f"{clips['opening']['video']}/body.mp4"
            for order in (("opening", "body"), ("body", "opening")):
                with self.subTest(conflicting_exports=order):
                    self.plan["sample_excerpts"] = {name: clips[name] for name in order}
                    self.write("plan.json", self.plan)
                    result = self.cli(plan, "--stage", "plan", "--native-editor-receipt", self.native_receipt(docs))
                    self.assertEqual(1, result.returncode)
                    self.assertIn("excerpt files must not contain one another", result.stderr)
            self.plan["sample_excerpts"] = clips
            clips["body"]["video"] = valid_name
            self.write("plan.json", self.plan)
            receipt = self.native_receipt(docs)
            before = self.cli(plan, "--stage", "plan", "--native-editor-receipt", receipt)
            self.assertEqual(0, before.returncode, before.stderr)
            root = Path(transfer)
            entries = json.loads(Path(receipt).read_bytes())["files"]
            for name in ("plan.json", script):
                dest = root / name
                dest.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(entries[name]["resolved"], dest)
                self.assertEqual(entries[name]["sha256"], file_hash(dest))
            after = self.cli(plan, "--stage", "plan", "--native-editor-receipt", receipt)
            with self.subTest(stage="transfer"):
                self.assertEqual(0, after.returncode, after.stderr)
                self.assertEqual(json.loads(before.stdout)["native_receipt_digest"], json.loads(after.stdout)["native_receipt_digest"])
            bundle = {}
            (self.project / "linked/samples").mkdir()
            (root / "linked/samples").mkdir()
            for key, clip in clips.items():
                name = clip["video"]
                source, tools = self.make_video(duration=6 if key == "opening" else 7, name=name)
                shutil.copyfile(source, root / name)
                bundle[key] = {"video": {"path": name, "sha256": file_hash(Path(source))},
                               "timing": self.timing if key == "opening" else {"excerpt_scenes": []}}
            args = (str(root / "plan.json"), "--stage", "sample", "--sample-bundle", self.write("bundle.json", bundle), *tools)
            captured = self.cli(*args)
            with self.subTest(stage="complete bundle"):
                self.assertEqual(0, captured.returncode, captured.stderr)
                excerpts = json.loads(captured.stdout)["evidence"]["excerpts"]
                reviews = {key: self.reviews(clip) for key, clip in excerpts.items()}
                del reviews["body"]["beginner"]
                verified = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
                self.assertEqual(0, verified.returncode, verified.stderr)
                self.assertTrue(json.loads(verified.stdout)["independent_cut_verdicts_verified"])
                del reviews["body"]["technical"]["frame_observation"]
                unobserved = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
                self.assertEqual(1, unobserved.returncode)
                self.assertIn("technical frame observation", unobserved.stderr)
            bundle["body"]["timing"] = {}
            self.write("bundle.json", bundle)
            omitted_map = self.cli(*args)
            self.assertEqual(0, omitted_map.returncode, omitted_map.stderr)
            bundle["body"]["video"]["sha256"] = "0" * 64
            self.write("bundle.json", bundle)
            self.assertIn("Stale artifact: linked/samples/body.mp4", self.cli(*args).stderr)

    def test_native_input_drift_during_playback_hash(self):
        with tempfile.TemporaryDirectory() as external:
            root = Path(external)
            for version in ("first", "second"):
                (root / version).mkdir()
            link = self.project / "linked"
            directory_link(link, root / "first")
            self.timing["editor_preview"] = {"composition": "Lesson", "timeline": "timeline.jsx", "fps": 10,
                                             "frame_count": 60, "active_inputs": ["timeline.jsx"]}
            (self.project / "timeline.jsx").write_text("export default 'preview';")
            revision = self.project / "revision.txt"
            revision.write_text("r17")
            plan = self.write("plan.json", self.plan)
            name = "linked/timing.json"
            timing = self.write(name, self.timing)
            shutil.copyfile(timing, root / "second/timing.json")
            receipt = self.native_receipt(["plan.json", name, self.script.name, "timeline.jsx", "revision.txt"])
            args = (plan, "--stage", "rough", "--timing", timing, "--native-editor-receipt", receipt)
            control = self.cli(*args)
            self.assertEqual(0, control.returncode, control.stderr)
            # Run the real parser with a deterministic mutation during its active playback hash.
            wrapper = self.project / "interleaving.py"
            for mode in ("revision", "target"):
                wrapper.write_text(textwrap.dedent(f"""
                    import os, sys
                    from pathlib import Path
                    sys.path[:0] = [{str(SCRIPTS)!r}, {str(Path(__file__).parent)!r}]
                    import video_project
                    from test_cut_review import directory_link
                    original = video_project.file_hash
                    def interleaved(path):
                        value = original(path)
                        if path.name == 'timeline.jsx':
                            if {mode!r} == 'target':
                                link = Path({str(link)!r})
                                if os.name == 'nt':
                                    link.rmdir()
                                else:
                                    link.unlink()
                                directory_link(link, Path({str(root / 'second')!r}))
                            else:
                                Path({str(revision)!r}).write_text('r18')
                            print('interleaved {mode} during timeline hash', file=sys.stderr)
                        return value
                    video_project.file_hash = interleaved
                    raise SystemExit(video_project.main())
                    """), encoding="utf-8")
                result = self.cli(*args, entrypoint=wrapper)
                with self.subTest(mode=mode):
                    self.assertIn(f"interleaved {mode}", result.stderr)
                    self.assertEqual(1, result.returncode, "Changed native input accepted")
                    diagnostic = ("revision.txt: project-native input bytes changed" if mode == "revision" else
                                  "linked/timing.json: project-native input resolution changed")
                    self.assertIn(diagnostic, result.stderr)
                revision.write_text("r17")

    def test_native_rough_requires_stable_playback_inputs_through_verification(self):
        timeline = self.project / "timeline.jsx"
        timeline.write_text("export default 'preview';", encoding="utf-8")
        (self.project / "revision.txt").write_text("r17", encoding="utf-8")
        self.timing["editor_preview"] = {"composition": "Lesson", "timeline": timeline.name, "fps": 10,
                                         "frame_count": 60, "active_inputs": [timeline.name]}
        plan = self.write("plan.json", self.plan)
        timing = self.write("timing.json", self.timing)
        receipt = self.native_receipt(["plan.json", "timing.json", self.script.name, timeline.name, "revision.txt"])
        args = (plan, "--stage", "rough", "--timing", timing, "--native-editor-receipt", receipt)
        control = self.cli(*args)
        self.assertEqual(0, control.returncode, control.stderr)
        reviews = self.write("reviews.json", self.reviews(json.loads(control.stdout)["evidence"]))
        approved = self.cli(*args, "--reviews", reviews)
        self.assertEqual(0, approved.returncode, approved.stderr)
        self.assertTrue(json.loads(approved.stdout)["independent_cut_verdicts_verified"])

        for change, diagnostic in (("bytes", "input bytes changed"), ("metadata", "input changed during verification")):
            with self.subTest(change=change):
                playback_reads = 0

                def observed_hash(path):
                    nonlocal playback_reads
                    value = file_hash(path)
                    if path == timeline:
                        playback_reads += 1
                        if playback_reads == 2:
                            if change == "bytes":
                                return "0" * 64
                            info = timeline.stat()
                            os.utime(timeline, ns=(info.st_atime_ns, info.st_mtime_ns + 2_000_000_000))
                    return value

                argv = ["video_project.py", "cut-check", *args, "--reviews", reviews]
                errors = StringIO()
                with patch.object(sys, "argv", argv), patch.object(video_project, "file_hash", side_effect=observed_hash):
                    with redirect_stdout(StringIO()), redirect_stderr(errors):
                        self.assertEqual(1, video_project.main(), errors.getvalue())
                self.assertIn(f"{timeline.name}: project-native {diagnostic}", errors.getvalue())

    def test_each_scene_join_needs_its_own_observation_inside_a_broad_window(self):
        self.plan["targeted_checks"] = {"label": {"kind": "transition", "occurrence": 1,
            "expected": "Only one state label is visible.", "scene_ids": ["timer", "refill"], "include_in_sample": False}}
        self.timing["targeted_checks"] = {"label": [18, 23]}
        self.timing["transition_windows"] = [[16, 34], [19, 21]]
        args = self.encoded_args()
        capture = self.cli(*args)
        self.assertEqual(0, capture.returncode, capture.stderr)
        evidence = json.loads(capture.stdout)["evidence"]
        self.assertEqual([i / 10 for i in range(16, 35)], [evidence["samples"][str(i)]["seconds"] for i in range(16, 35)])
        reviews = self.reviews(evidence)
        complete = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
        self.assertEqual(0, complete.returncode, complete.stderr)
        self.assertTrue(json.loads(complete.stdout)["independent_cut_verdicts_verified"])
        checks = reviews["technical"]["transition_checks"]
        checks[:] = [check for check in checks if check["frames"] != [29, 31]]
        partial = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
        self.assertEqual(1, partial.returncode, "Verified with one exact join observation missing")
        self.assertIn("missing [[29, 31]]", partial.stderr)

    def test_single_visual_sample_checks_declared_joins_without_targeted_checks(self):
        self.plan.update(format="visual-study", scope="sample", audio="silent")
        self.timing = {"scenes": [], "excerpt_scenes": [{"id": "timer", "start": 0, "end": 40}]}
        args = self.encoded_args(stage="sample", duration=4)
        for joined in (False, True):
            if joined:
                self.timing["excerpt_scenes"][0]["end"] = 20
                self.timing["excerpt_scenes"].append({"id": "refill", "start": 20, "end": 40})
                self.write("timing.json", self.timing)
            capture = self.cli(*args)
            self.assertEqual(0, capture.returncode, capture.stderr)
            evidence = json.loads(capture.stdout)["evidence"]
            reviews = self.reviews(evidence)
            del reviews["beginner"]
            technical = reviews.pop("technical")
            reviews["visual"]["layout_checks"][0].update(frames=[5], observation="The clock is centered.")
            reviews["editorial"]["progression"]["frames"] = [5, 25]
            reviews["playback"]["coverage"] = "continuous_1x_picture"
            result = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
            if not joined:
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertTrue(json.loads(result.stdout)["independent_cut_verdicts_verified"])
                continue
            with self.subTest(omitted="technical verdict"):
                self.assertEqual(1, result.returncode, "Two declared scenes verified without technical review")
                self.assertIn("Missing required cut review verdicts", result.stderr)
            reviews["technical"] = technical
            technical["transition_checks"] = []
            result = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
            with self.subTest(omitted="join window"):
                self.assertEqual(1, result.returncode)
                self.assertIn("missing [[19, 21]]", result.stderr)
            technical["transition_checks"].append({"frames": [19, 21], "observation": "Exactly one request crosses the cut."})
            result = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertTrue(json.loads(result.stdout)["independent_cut_verdicts_verified"])

    def test_native_cut_handoff_preserves_frozen_plan_for_sample_and_final(self):
        with tempfile.TemporaryDirectory() as external, tempfile.TemporaryDirectory() as transfer:
            shared = self.project / "linked"
            if os.name == "nt":
                subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(shared), external], check=True, capture_output=True)
            else:
                shared.symlink_to(external, target_is_directory=True)
            source = Path(external) / self.script.name
            shutil.copyfile(self.script, source)
            document_name = f"linked/{self.script.name}"
            self.plan["production_document"]["path"] = document_name
            self.timing["editor_preview"] = {"composition": "Lesson", "timeline": "timeline.jsx", "fps": 10,
                                             "frame_count": 60, "active_inputs": ["timeline.jsx"]}
            (self.project / "timeline.jsx").write_text("export default 'native preview';")
            (self.project / "revision.txt").write_text("r17")
            video, tools = self.make_video()
            plan = self.write("plan.json", self.plan)
            timing = self.write("timing.json", self.timing)
            plan_hash = file_hash(Path(plan))
            docs = ["plan.json", document_name, "timing.json"]
            files = {name: {"resolved": str((self.project / name).resolve()), "sha256": file_hash(self.project / name)}
                     for name in [*docs, "revision.txt", "timeline.jsx"]}
            native = {"project": str(self.project), "revision": "r17", "revision_file": "revision.txt"}
            for stage, names in (("plan", ["plan.json", document_name, "revision.txt"]), ("rough", list(files))):
                receipt = self.write(f"native-{stage}.json", {**native, "files": {name: files[name] for name in names}})
                native_args = (plan, "--stage", stage, "--native-editor-receipt", receipt)
                if stage == "rough":
                    native_args += ("--timing", timing)
                result = self.cli(*native_args)
                self.assertEqual(0, result.returncode, result.stderr)
            frozen_receipt = json.loads(result.stdout)["evidence"]["editor_manifest_digest"]
            for stage in ("sample", "encoded"):
                blocked = self.cli(plan, "--stage", stage, "--video", video, "--timing", timing, *tools)
                self.assertEqual(1, blocked.returncode)
                self.assertIn(f"Linked artifacts are unsupported: {document_name}", blocked.stderr)

            # Transfer only media-review inputs verified by the current native receipt.
            root = Path(transfer)
            for name in docs:
                entry = files[name]
                self.assertEqual(str((self.project / name).resolve(strict=True)), entry["resolved"])
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with Path(entry["resolved"]).open("rb") as verified, target.open("xb") as copied:
                    shutil.copyfileobj(verified, copied)
                self.assertEqual(entry["sha256"], file_hash(target))
            rechecked = self.cli(*native_args)
            self.assertEqual(0, rechecked.returncode, rechecked.stderr)
            self.assertEqual(frozen_receipt, json.loads(rechecked.stdout)["evidence"]["editor_manifest_digest"])
            self.assertEqual(plan_hash, file_hash(root / "plan.json"))
            for corrupted in (False, True):
                if corrupted:
                    (root / document_name).write_bytes(b"changed after transfer")
                for stage in ("sample", "encoded"):
                    args = (str(root / "plan.json"), "--stage", stage, "--video", video,
                            "--timing", str(root / "timing.json"), *tools)
                    result = self.cli(*args)
                    if corrupted:
                        self.assertEqual(1, result.returncode)
                        self.assertIn(f"Stale artifact: {document_name}", result.stderr)
                    else:
                        self.assertEqual(0, result.returncode, result.stderr)
                        evidence = json.loads(result.stdout)["evidence"]
                        self.assertEqual(file_hash(Path(video)), evidence["video_sha256"])
                        reviews = self.write(f"{stage}-reviews.json", self.reviews(evidence))
                        verified = self.cli(*args, "--reviews", reviews)
                        self.assertEqual(0, verified.returncode, verified.stderr)
                        self.assertTrue(json.loads(verified.stdout)["independent_cut_verdicts_verified"])
            self.assertEqual(plan_hash, file_hash(Path(plan)))
            self.assertEqual(files[document_name]["sha256"], file_hash(source))

    def test_targeted_label_check_cannot_approve_general_join_continuity(self):
        self.plan["targeted_checks"] = {"label": {"kind": "transition", "occurrence": 1,
            "expected": "WAIT and REPLAY are mutually exclusive.", "scene_ids": ["timer", "refill"], "include_in_sample": False}}
        self.timing["targeted_checks"] = {"label": [18, 23]}
        args = self.encoded_args()
        result = self.cli(*args)
        self.assertEqual(0, result.returncode, result.stderr)
        evidence = json.loads(result.stdout)["evidence"]
        self.assertEqual([1.8, 1.9, 2.0, 2.1, 2.2, 2.3], [evidence["samples"][str(i)]["seconds"] for i in range(18, 24)])
        reviews = self.reviews(evidence)
        review_file = self.write("reviews.json", reviews)
        result = self.cli(*args, "--reviews", review_file)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertTrue(json.loads(result.stdout)["independent_cut_verdicts_verified"])
        observations = reviews["technical"]["transition_checks"]
        observations[:] = [item for item in observations if not item["frames"][0] < 20 < item["frames"][1]]
        result = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
        self.assertEqual(1, result.returncode, "Label-only verdict verified: " + str(result.returncode))
        self.assertIn("transition_checks must cover every required frame or window; missing [[19, 21]]", result.stderr)

    def test_targeted_opening_cannot_move_the_walkthrough_and_action_to_the_payoff(self):
        args = self.encoded_args()
        result = self.cli(*args)
        self.assertEqual(0, result.returncode, result.stderr)
        self.timing["opening"].update(walkthrough=55, first_action=[50, 54])
        self.write("timing.json", self.timing)
        result = self.cli(*args)
        self.assertEqual(1, result.returncode, "Payoff accepted as opening: " + str(result.returncode))
        self.assertIn("walkthrough onset must be in the frozen walkthrough scene", result.stderr)

    def test_targeted_native_plan_and_rough_bind_linked_cut_documents(self):
        with tempfile.TemporaryDirectory() as assets:
            self.timing["editor_preview"] = {"composition": "Lesson", "timeline": "timeline.jsx", "fps": 10,
                                             "frame_count": 60, "active_inputs": ["timeline.jsx"]}
            self.plan["production_document"]["path"] = "script/script.txt"
            original = {"plan/plan.json": json.dumps(self.plan).encode(), "script/script.txt": self.script.read_bytes(),
                        "timing/timing.json": json.dumps(self.timing).encode()}

            def link(name, target):
                directory = (self.project / name).parent
                if os.name == "nt":
                    subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(directory), str(target)],
                                   check=True, capture_output=True)
                else:
                    directory.symlink_to(target, target_is_directory=True)

            def unlink(name):
                directory = (self.project / name).parent
                if os.name == "nt":
                    directory.rmdir()
                else:
                    directory.unlink()

            for name, data in original.items():
                for version in ("v1", "v2"):
                    dest = Path(assets) / version / name
                    dest.parent.mkdir(parents=True)
                    dest.write_bytes(data)
                link(name, (Path(assets) / "v1" / name).parent)
            (self.project / "revision.txt").write_text("r17")
            (self.project / "timeline.jsx").write_text("export default 'preview';")
            for stage in ("plan", "rough"):
                names = ["plan/plan.json", "script/script.txt", "revision.txt"]
                opts = []
                if stage == "rough":
                    names += ["timing/timing.json", "timeline.jsx"]
                    opts = ["--timing", str(self.project / "timing/timing.json")]
                files = {name: {"resolved": str((self.project / name).resolve()), "sha256": file_hash(self.project / name)}
                         for name in names}
                native = self.write("native.json", {"project": str(self.project), "revision": "r17",
                                                    "revision_file": "revision.txt", "files": files})
                args = (str(self.project / "plan/plan.json"), "--project", str(self.project), "--stage", stage,
                        "--native-editor-receipt", native, *opts)
                with self.subTest(stage=stage, case="valid"):
                    result = self.cli(*args)
                    self.assertEqual(0, result.returncode, result.stderr)
                    if stage == "plan":
                        frozen = json.loads(result.stdout)
                        self.assertEqual("r17", frozen["native_revision"])
                        self.assertEqual(64, len(frozen["native_receipt_digest"]))
                    else:
                        reviews = self.reviews(json.loads(result.stdout)["evidence"])
                        verified = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
                        self.assertEqual(0, verified.returncode, verified.stderr)
                        self.assertTrue(json.loads(verified.stdout)["independent_cut_verdicts_verified"])
                for name in sorted(original.keys() & files.keys()):
                    target = Path(assets) / "v1" / name
                    target.write_bytes(original[name] + b" ")
                    with self.subTest(stage=stage, name=name, case="bytes"):
                        result = self.cli(*args)
                        self.assertEqual(1, result.returncode)
                        self.assertIn(f"{name}: project-native input bytes changed", result.stderr)
                    target.write_bytes(original[name])
                    unlink(name)
                    link(name, (Path(assets) / "v2" / name).parent)
                    with self.subTest(stage=stage, name=name, case="target"):
                        result = self.cli(*args)
                        self.assertEqual(1, result.returncode)
                        self.assertIn(f"{name}: project-native input resolution changed", result.stderr)
                    unlink(name)
                    link(name, target.parent)
            result = self.cli(str(self.project / "plan/plan.json"), "--project", str(self.project), "--stage", "plan")
            self.assertEqual(1, result.returncode)
            self.assertIn("Linked artifacts are unsupported", result.stderr)
            # Isolate the timing-path check from the production-document check.
            self.plan["production_document"]["path"] = self.script.name
            plan = self.write("plan.json", self.plan)
            names = ["plan.json", self.script.name, "timing/timing.json", "timeline.jsx", "revision.txt"]
            files = {name: {"resolved": str((self.project / name).resolve()), "sha256": file_hash(self.project / name)}
                     for name in names}
            native = self.write("native.json", {"project": str(self.project), "revision": "r17",
                                                "revision_file": "revision.txt", "files": files})
            result = self.cli(plan, "--stage", "rough", "--native-editor-receipt", native, "--timing",
                              str(self.project / "timing/timing.json"))
            self.assertEqual(0, result.returncode, result.stderr)

    def test_cli_binds_real_decoded_timestamps_and_keeps_unreviewed_evidence_pending(self):
        ffmpeg, ffprobe = self.media_tools()
        video = self.project / "cut.mp4"
        self.plan["resolution_scene"] = "stop"
        self.timing["resolution_frame"] = 45
        self.plan["targeted_checks"] = {
            "roof": {"kind": "geometry", "occurrence": 1, "scene_ids": ["timer"], "expected": "Roof edges are parallel.", "include_in_sample": False},
            "join": {"kind": "transition", "occurrence": 1, "expected": "Only one request pin remains visible.",
                     "scene_ids": ["timer", "refill"], "include_in_sample": False},
            "outbound": {"kind": "transition", "occurrence": 1, "expected": "Pin leaves.", "scene_ids": ["shared"], "include_in_sample": False},
            "return": {"kind": "transition", "occurrence": 2, "expected": "Pin returns.", "scene_ids": ["shared"], "include_in_sample": False},
            "return-label": {"kind": "geometry", "occurrence": 2, "expected": "Returned pin has one label.", "scene_ids": ["shared"], "include_in_sample": False},
        }
        self.timing["targeted_checks"] = {"roof": [15], "join": [18, 23], "outbound": [31, 34], "return": [35, 38], "return-label": [36]}
        self.timing["geometry_frames"] = [35]
        encode = [ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i"]
        audio = ["-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-c:v", "mpeg4"]
        subprocess.run([*encode, "testsrc2=size=96x96:rate=10:duration=6", *audio, str(video)], check=True, timeout=30)
        args = (self.write("plan.json", self.plan), "--stage", "encoded", "--video", str(video),
                "--timing", self.write("timing.json", self.timing), "--ffmpeg", ffmpeg, "--ffprobe", ffprobe)
        for wrong_return in ([31, 34], [30, 32], [33, 35]):
            with self.subTest(wrong_return=wrong_return):
                invalid = deepcopy(self.timing)
                invalid["targeted_checks"]["return"] = wrong_return
                self.write("timing.json", invalid)
                result = self.cli(*args)
                self.assertEqual(1, result.returncode)
                self.assertIn("distinct events must have separate windows in order", result.stderr)
        self.write("timing.json", self.timing)
        result = self.cli(*args)
        self.assertEqual(0, result.returncode, result.stderr)
        output = json.loads(result.stdout)
        self.assertFalse(output["independent_cut_verdicts_verified"])
        evidence = output["evidence"]
        archived_entry = Path(__file__).resolve().parents[1] / "tools/system-design-video/scripts/video_project.py"
        archived_result = self.cli(*args, entrypoint=archived_entry)
        self.assertEqual(0, archived_result.returncode, archived_result.stderr)
        self.assertEqual(evidence["samples"], json.loads(archived_result.stdout)["evidence"]["samples"])
        self.assertEqual(file_hash(video), evidence["video_sha256"])
        self.assertEqual(45, evidence["editorial_frame"])
        separate = self.separate_reviews(evidence)
        approved = self.cli(*args, "--reviews", self.write("separate.json", separate))
        self.assertEqual(0, approved.returncode, approved.stderr)
        self.assertTrue(json.loads(approved.stdout)["cut_review_records_valid"])
        separate["playback"]["export_sha256"] = "stale"
        blocked = self.cli(*args, "--reviews", self.write("separate.json", separate))
        self.assertIn("exact reviewed export", blocked.stderr)
        self.assertIn("45", evidence["samples"])
        self.assertEqual({scene["id"]: 1.0 for scene in self.plan["scenes"]}, evidence["scene_seconds"])
        self.assertEqual(0.7, evidence["samples"]["7"]["seconds"])
        self.assertEqual(5.9, evidence["samples"]["59"]["seconds"])
        self.assertEqual([18, 23], evidence["targeted_checks"]["join"]["frames"])
        self.assertIn([19, 21], evidence["transition_windows"])
        self.assertEqual([15], evidence["targeted_checks"]["roof"]["frames"])
        self.assertEqual(1.5, evidence["samples"]["15"]["seconds"])
        self.assertEqual([1.8, 1.9, 2.0, 2.1, 2.2, 2.3],
                         [evidence["samples"][str(frame)]["seconds"] for frame in range(18, 24)])
        verdicts = self.reviews(evidence)
        for bad_ending in ([0], [0, 59]):
            with self.subTest(bad_ending=bad_ending):
                verdicts["editorial"]["ending_or_handoff"]["frames"] = bad_ending
                result = self.cli(*args, "--reviews", self.write("reviews.json", verdicts))
                self.assertEqual(1, result.returncode)
                self.assertIn("must cite the actual resolution or handoff frame", result.stderr)
        verdicts["editorial"]["ending_or_handoff"]["frames"] = [43, 45]
        reviews = Path(self.write("reviews.json", verdicts))
        result = self.cli(*args, "--reviews", str(reviews))
        self.assertEqual(0, result.returncode, result.stderr)
        receipt = json.loads(result.stdout)
        self.assertTrue(receipt["independent_cut_verdicts_verified"])
        self.assertEqual(file_hash(reviews), receipt["reviews_sha256"])
        subprocess.run([*encode, "color=black:size=96x96:rate=10:duration=6", *audio, "-y", str(video)],
                       check=True, timeout=30)
        result = self.cli(*args)
        self.assertEqual(1, result.returncode)
        self.assertIn("repeats identical frames", result.stderr)

    def test_rough_editor_review_binds_the_snapshot_and_action_observations(self):
        timeline = self.project / "timeline.jsx"
        timeline.write_text("export {default} from './scene.jsx';", encoding="utf-8")
        scene = self.project / "scene.jsx"
        scene.write_text("export default 'initial revision';", encoding="utf-8")
        self.timing["editor_preview"] = {"composition": "Lesson", "timeline": timeline.name, "fps": 10, "frame_count": 60,
                                         "active_inputs": [timeline.name, scene.name]}
        inputs = self.project / "inputs"
        inputs.mkdir()
        plan_path = self.write("inputs/plan.json", self.plan)
        timing_path = self.write("inputs/timing.json", self.timing)
        command = [sys.executable, "-B", str(SCRIPTS / "video_project.py"), "snapshot", str(self.project),
                   "--plan", plan_path, "--path", inputs.name, "--path", self.script.name]
        def snapshot(*extra):
            result = subprocess.run([*command, *extra], capture_output=True, text=True, timeout=30, check=True)
            return self.write("manifest.json", json.loads(result.stdout))

        manifest = snapshot("--path", timeline.name)
        options = ("--project", str(self.project), "--editor-manifest", manifest)
        args = (plan_path, "--timing", timing_path, *options)
        result = self.cli(*args, "--stage", "rough")
        self.assertEqual(1, result.returncode)
        self.assertIn("missing declared cut or playback inputs: scene.jsx", result.stderr)
        snapshot("--path", timeline.name, "--path", scene.name)
        result = self.cli(*args, "--stage", "encoded")
        self.assertEqual(1, result.returncode)
        self.assertIn("requires --video", result.stderr)
        result = self.cli(*args, "--stage", "rough")
        self.assertEqual(0, result.returncode, result.stderr)
        pending = json.loads(result.stdout)
        self.assertFalse(pending["independent_cut_verdicts_verified"])
        evidence = pending["evidence"]
        self.assertNotIn("samples", evidence)
        self.assertIn(59, evidence["inspection_frames"])
        alias = self.project / "linked-inputs"
        directory_link(alias, inputs)
        for supplied_plan, supplied_timing, missing in (
            (str(alias / "plan.json"), timing_path, "linked-inputs/plan.json"),
            (plan_path, str(alias / "timing.json"), "linked-inputs/timing.json"),
        ):
            with self.subTest(logical_path=missing):
                result = self.cli(supplied_plan, "--timing", supplied_timing, *options, "--stage", "rough")
                self.assertEqual(1, result.returncode)
                self.assertIn(f"Snapshot missing the declared logical file: {missing}", result.stderr)
        result = self.cli(plan_path, *options, "--stage", "rough")
        self.assertEqual(1, result.returncode)
        self.assertIn("requires --timing", result.stderr)
        verdicts = self.reviews(evidence)
        editor_actions = verdicts["visual"].pop("editor_actions")
        verdicts["technical"]["editor_preview"] = {
            **self.timing["editor_preview"], "composition": "other", "inputs_checked": "Timeline source and props."}
        reviews = Path(self.write("reviews.json", verdicts))
        result = self.cli(*args, "--stage", "rough", "--reviews", str(reviews))
        self.assertEqual(1, result.returncode)
        self.assertIn("observed composition", result.stderr)
        verdicts["technical"]["editor_preview"]["composition"] = "Lesson"
        verdicts["technical"]["editor_preview"]["active_inputs"] = [timeline.name]
        self.write(reviews.name, verdicts)
        result = self.cli(*args, "--stage", "rough", "--reviews", str(reviews))
        self.assertEqual(1, result.returncode)
        self.assertIn("confirm every active playback input", result.stderr)
        verdicts["technical"]["editor_preview"]["active_inputs"].append(scene.name)
        self.write(reviews.name, verdicts)
        result = self.cli(*args, "--stage", "rough", "--reviews", str(reviews))
        self.assertEqual(1, result.returncode)
        self.assertIn("frame-stepped editor actions", result.stderr)
        verdicts["visual"]["editor_actions"] = editor_actions
        self.write(reviews.name, verdicts)
        for suffix in (b"", b"\r\n"):
            with reviews.open("ab") as stream:
                stream.write(suffix)
            result = self.cli(*args, "--stage", "rough", "--reviews", str(reviews))
            self.assertEqual(0, result.returncode, result.stderr)
            receipt = json.loads(result.stdout)
            self.assertTrue(receipt["independent_cut_verdicts_verified"])
            self.assertEqual(file_hash(reviews), receipt["reviews_sha256"])
        scene.write_text("export default 'new revision';", encoding="utf-8")
        result = self.cli(*args, "--stage", "rough", "--reviews", str(reviews))
        self.assertEqual(1, result.returncode)
        self.assertIn("changed since snapshot", result.stderr)

    def test_split_sample_verifies_each_assigned_file_and_all_required_verdicts(self):
        ffmpeg, ffprobe = self.media_tools()
        self.plan["targeted_checks"] = {
            "pin": {"kind": "transition", "scene_ids": ["stop"], "occurrence": 1,
                    "expected": "Only one request pin arrives.", "include_in_sample": True}}
        self.plan["sample_excerpts"] = {
            "intro": {"video": "intro.mp4", "opening": True, "checks": []},
            "handoff": {"video": "handoff.mp4", "opening": False, "checks": ["pin"], "handoff_scene": "stop"}}
        bundle = {}
        for name, tone in (("intro", 440), ("handoff", 880)):
            video = self.project / self.plan["sample_excerpts"][name]["video"]
            picture = "testsrc2=size=96x96:rate=10:duration=6" + (",hflip" if name == "handoff" else "")
            subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i", picture,
                            "-f", "lavfi", "-i", f"sine=frequency={tone}:duration=6", "-c:v", "mpeg4", str(video)],
                           check=True, timeout=30)
            bundle[name] = {"video": {"path": video.name, "sha256": file_hash(video)}}
        bundle["intro"]["timing"] = {"opening": self.timing["opening"], "laptop_intro": self.timing["laptop_intro"],
                                     "excerpt_scenes": self.timing["excerpt_scenes"]}
        bundle["handoff"]["timing"] = {"excerpt_scenes": [{"id": "stop", "start": 0, "end": 60}],
                                       "targeted_checks": {"pin": [18, 23]}, "resolution_frame": 45}
        plan = self.write("plan.json", self.plan)
        args = (plan, "--stage", "sample", "--ffmpeg", ffmpeg, "--ffprobe", ffprobe)

        def run(files, reviews=None):
            review_args = [] if reviews is None else ["--reviews", self.write("reviews.json", reviews)]
            return self.cli(*args, "--sample-bundle", self.write("bundle.json", files), *review_args)

        result = self.cli(*args, "--video", str(self.project / "intro.mp4"), "--timing", self.write("timing.json", bundle["intro"]["timing"]))
        self.assertEqual(1, result.returncode)
        self.assertIn("requires --sample-bundle", result.stderr)
        result = run(bundle)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertFalse(json.loads(result.stdout)["independent_cut_verdicts_verified"])
        clips = json.loads(result.stdout)["evidence"]["excerpts"]
        self.assertEqual({"intro", "handoff"}, set(clips))
        for name, evidence in clips.items():
            self.assertEqual(bundle[name]["video"]["sha256"], evidence["video_sha256"])
            self.assertEqual(name, evidence["excerpt_id"])
        self.assertEqual(10, clips["intro"]["editorial_frame"])
        self.assertEqual(45, clips["handoff"]["editorial_frame"])
        self.assertIn("2", clips["intro"]["samples"])  # Physical moving lid.
        self.assertIn("21", clips["handoff"]["samples"])
        self.assertNotIn("targeted_checks", clips["intro"])
        verdicts = {name: self.reviews(evidence) for name, evidence in clips.items()}
        del verdicts["handoff"]["beginner"]
        del verdicts["handoff"]["visual"]["laptop_intro"]
        del verdicts["handoff"]["visual"]["hands_free_physical_laptop"]
        result = run(bundle, verdicts)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertTrue(json.loads(result.stdout)["independent_cut_verdicts_verified"])
        self.assertEqual(file_hash(self.project / "reviews.json"), json.loads(result.stdout)["reviews_sha256"])

        for files in ({"intro": bundle["intro"]}, {**bundle, "unknown": bundle["intro"]},
                      {"intro": bundle["handoff"], "handoff": bundle["intro"]}):
            self.assertEqual(1, run(files).returncode)
        misplaced = deepcopy(bundle)
        misplaced["intro"]["timing"]["targeted_checks"] = misplaced["handoff"]["timing"].pop("targeted_checks")
        self.assertIn("unexpected check IDs: pin", run(misplaced).stderr)
        missing_intro = deepcopy(bundle)
        del missing_intro["intro"]["timing"]["laptop_intro"]
        self.assertIn("physical laptop intro", run(missing_intro).stderr)
        wrong_hash = deepcopy(bundle)
        wrong_hash["intro"]["video"]["sha256"] = bundle["handoff"]["video"]["sha256"]
        self.assertIn("Stale artifact", run(wrong_hash).stderr)
        self.assertIn("exactly the frozen excerpt IDs", run(bundle, {"intro": verdicts["intro"]}).stderr)
        wrong = deepcopy(verdicts)
        wrong["handoff"]["technical"] = verdicts["intro"]["technical"]
        self.assertIn("stale cut evidence", run(bundle, wrong).stderr)
        wrong = deepcopy(verdicts)
        wrong["intro"]["editorial"]["reviewer_id"] = "intro-editor"
        wrong["handoff"]["visual"]["reviewer_id"] = "intro-editor"
        self.assertIn("distinct across the sample round", run(bundle, wrong).stderr)
        wrong = deepcopy(verdicts)
        wrong["handoff"]["playback"]["coverage"] = "sampled_frames"
        self.assertIn("listening is pending", run(bundle, wrong).stderr)
        wrong = deepcopy(verdicts)
        del wrong["intro"]["beginner"]
        self.assertIn("Missing required cut review verdicts", run(bundle, wrong).stderr)

    def test_visual_sample_handoff_can_precede_its_outro(self):
        self.plan.update(format="visual-study", scope="sample", audio="silent", sample_handoff_scene="payoff")
        self.timing["excerpt_scenes"] = [{"id": "payoff", "start": 30, "end": 48}]
        self.timing["resolution_frame"] = 42
        cut_review.check_plan(self.plan, self.project)
        evidence = self.evidence(stage="sample")
        self.assertEqual(42, evidence["editorial_frame"])
        verdicts = self.reviews(evidence)
        del verdicts["beginner"], verdicts["technical"]
        verdicts["playback"]["coverage"] = "continuous_1x_picture"
        cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts["editorial"]["ending_or_handoff"]["frames"] = [59]
        with self.assertRaisesRegex(ValueError, "cite the actual resolution or handoff"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

    def test_visual_study_can_document_a_contribution_to_its_own_brief(self):
        self.plan.update(format="visual-study", audio="silent")
        evidence = self.evidence()
        verdicts = self.reviews(evidence)
        del verdicts["beginner"]
        verdicts["playback"]["coverage"] = "continuous_1x_picture"
        for scene in verdicts["visual"]["scenes"].values():
            scene["contribution_to_brief"] = "The change in silhouette establishes the new focal point."
        cut_review.check_reviews(self.plan, evidence, verdicts)

    def test_log_compaction_lesson_can_teach_with_one_stable_layout(self):
        ffmpeg, ffprobe = self.media_tools()
        words = ("Compaction keeps the latest value for each key.", "Watch the cleaner discard an older price.",
                 "Replay reads the surviving price.")
        self.script.write_text("\n".join(words), encoding="utf-8")
        self.plan["production_document"]["sha256"] = file_hash(self.script)
        shot = {"id": "log", "composition": "One fixed row of price cards", "action": "The older card disappears.",
                "purpose": "Show which value replay can recover."}
        self.plan.update(format="lesson", scenes=[shot], resolution_scene="log")
        del self.plan["laptop_intro"], self.timing["laptop_intro"]
        opening = {"mechanism": "log compaction", "action": shot["action"], "walkthrough_scene": "log"}
        opening.update({key: {"line": i + 1, "quote": words[i]} for i, key in enumerate(cut_review.OPENING_FIELDS)})
        self.plan["opening"] = opening
        questions = {"actor": "Who removes the older price?", "choice": "Why retain the newer price?",
                     "consequence": "What can a replay recover?"}
        self.plan["comprehension_questions"] = questions
        self.timing["scenes"] = self.timing["excerpt_scenes"] = [{"id": "log", "start": 0, "end": 60, "action": [0, 7]}]
        picture = ("color=black:size=96x96:rate=10:duration=6,"
                   "drawbox=x=8:y=24:w=32:h=24:c=gray:t=fill:enable='lt(t,0.5)',"
                   "drawbox=x=56:y=24:w=32:h=24:c=blue:t=fill")
        video = self.project / "log.mp4"
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", picture, "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=6", "-c:v", "libx264", "-qp", "0", str(video)], check=True, timeout=30)
        plan = self.write("plan.json", self.plan)
        timing = self.write("timing.json", self.timing)
        for stage in ("sample", "rough", "encoded"):
            args = (plan, "--stage", stage, "--video", str(video), "--timing", timing, "--ffmpeg", ffmpeg, "--ffprobe", ffprobe)
            capture = self.cli(*args)
            self.assertEqual(0, capture.returncode, capture.stderr)
            evidence = json.loads(capture.stdout)["evidence"]
            reviews = self.reviews(evidence)
            visual = reviews["visual"]
            del visual["distinct_compositions_accepted"], visual["hands_free_physical_laptop"], visual["laptop_intro"]
            visual["layout_checks"] = [{"frames": [2, 6], "subject": "Gray older and blue current records share a row.",
                                        "motion": "The older record disappears while the newer one stays.",
                                        "balance": "The gap makes the removed value easy to locate.",
                                        "caption_area": "Both cards clear the bottom subtitle area.",
                                        "observation": "The blue card keeps its position throughout."}]
            for check in reviews["technical"]["transition_checks"]:
                check["observation"] = "The surviving blue record stays visible at the teaching handoff."
            beginner = reviews["beginner"]
            beginner["definition"].update(plain_language="An overwritten value can go.", observation="The voice describes replacing a price.")
            beginner["objective"]["observation"] = "I expect to see which price the cleaner keeps."
            beginner["first_action"]["observation"] = "The gray card disappears and the blue card stays."
            beginner["walkthrough_handoff"]["observation"] = "Replay starts from the remaining price."
            for key, description in (("progression", "The disappearance explains the gap."),
                                     ("pacing", "Both cards remain visible long enough to compare."),
                                     ("ending_or_handoff", "The blue record survives replay.")):
                reviews["editorial"][key]["observation"] = description
            # Narration and comprehension are synthetic receipts; the encoded sound is a test tone.
            playback = reviews["playback"]
            del playback["sound_effects_accepted"], playback["sound_effects"]
            playback["narration_continuity"]["observation"] = "The phrase about retention flows into the replay example."
            playback["playback_observation"]["observation"] = "The current price stays visible through the ending."
            for key, answer in (("actor", "The log cleaner."), ("choice", "The newer record gives the current price."),
                                ("consequence", "Replay recovers that newer price.")):
                playback["comprehension_answers"][key]["observation"] = answer
            approved = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
            self.assertEqual(0, approved.returncode, approved.stderr)
            self.assertTrue(json.loads(approved.stdout)["cut_review_records_valid"])
            if stage == "encoded":
                self.assertEqual(file_hash(video), playback["export_sha256"])
                playback["played_frames"] = [0, 56]
                blocked = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
                self.assertIn("first through the last frame", blocked.stderr)

    def test_one_scene_editor_study_requires_technical_without_targeted_or_join_checks(self):
        shot = self.plan["scenes"][0]
        self.plan.update(format="visual-study", audio="silent", scenes=[shot], resolution_scene=shot["id"])
        timeline = self.project / "timeline.jsx"
        timeline.write_text("export default 'study';")
        self.timing = {"scenes": [{"id": shot["id"], "start": 0, "end": 60, "action": [0, 7]}],
                       "resolution_frame": 55, "editor_preview": {"timeline": timeline.name, "composition": "Study",
                       "active_inputs": [timeline.name], "fps": 10, "frame_count": 60, "has_audio": False}}
        plan = self.write("plan.json", self.plan)
        timing = self.write("timing.json", self.timing)
        manifest = video_project.snapshot(self.project, ["plan.json", "timing.json", self.script.name, timeline.name],
                                          self.plan)
        args = (plan, "--stage", "rough", "--timing", timing, "--editor-manifest", self.write("manifest.json", manifest))
        capture = self.cli(*args)
        self.assertEqual(0, capture.returncode, capture.stderr)
        evidence = json.loads(capture.stdout)["evidence"]
        self.assertEqual([], evidence["geometry_frames"])
        self.assertEqual([], evidence["transition_windows"])
        self.assertEqual({}, evidence["targeted_checks"])
        reviews = self.reviews(evidence)
        del reviews["beginner"]
        passed = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
        self.assertEqual(0, passed.returncode, passed.stderr)
        self.assertTrue(json.loads(passed.stdout)["cut_review_records_valid"])
        technical = reviews["technical"]
        del technical["frame_observation"]
        for case, observation in (("absent", None), ("outside", {"frames": [60], "observation": "Past the cut."}),
                                  ("missing condition", {"frames": [55]})):
            with self.subTest(technical_observation=case):
                if observation is not None:
                    technical["frame_observation"] = observation
                blocked = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
                self.assertEqual(1, blocked.returncode)
                self.assertIn("technical frame observation", blocked.stderr)
        del reviews["technical"]
        missed = self.cli(*args, "--reviews", self.write("reviews.json", reviews))
        self.assertEqual(1, missed.returncode)
        self.assertIn("Missing required cut review verdicts", missed.stderr)

    def test_native_rough_editor_receipt_checks_the_resolved_link_and_live_revision(self):
        with tempfile.TemporaryDirectory() as asset_directory:
            link = self.project / "shared"
            original = Path(asset_directory) / "original"
            replacement = Path(asset_directory) / "replacement"
            for directory in (original, replacement):
                directory.mkdir()
                (directory / "board.txt").write_bytes(b"active asset")
                (directory / "captions.srt").write_bytes(b"1\n00:00:00,000 --> 00:00:01,000\nSignal")

            def link_directory(target):
                if os.name == "nt":
                    subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
                                   capture_output=True, check=True, timeout=10)
                else:
                    link.symlink_to(target, target_is_directory=True)

            link_directory(original)
            timeline = self.project / "timeline.jsx"
            timeline.write_text("export default 'shared/board.txt';", encoding="utf-8")
            revision = self.project / "native-revision.txt"
            revision.write_text("r17", encoding="utf-8")
            caption = "shared/captions.srt"
            self.plan["phone_review_files"] = {"rough": [caption]}
            self.timing["editor_preview"] = {"composition": "Lesson", "timeline": timeline.name, "fps": 10, "frame_count": 60,
                                             "active_inputs": [timeline.name, "shared/board.txt"]}
            plan = self.write("plan.json", self.plan)
            timing = self.write("timing.json", self.timing)
            names = ["plan.json", "timing.json", self.script.name, revision.name, timeline.name, "shared/board.txt", caption]
            files = {name: {"resolved": str((self.project / name).resolve()), "sha256": file_hash(self.project / name)}
                     for name in names}
            receipt = self.write("native.json", {"project": str(self.project), "revision": "r17",
                                                  "revision_file": revision.name, "files": files})
            args = (plan, "--timing", timing, "--native-editor-receipt", receipt)
            plan_sha = file_hash(Path(plan))
            frozen = self.cli(plan, "--stage", "plan")
            self.assertEqual(0, frozen.returncode, frozen.stderr)

            def rendered(stage):
                with self.subTest(overlay_stage=stage):
                    video, tools = self.make_video(name=f"{stage}.mp4")
                    media = (plan, "--stage", stage, "--video", video, "--timing", timing, *tools)
                    capture = self.cli(*media)
                    self.assertEqual(0, capture.returncode, capture.stderr)
                    clip = json.loads(capture.stdout)["evidence"]
                    self.assertEqual({}, clip.get("phone_review_files", {}))
                    verified = self.cli(*media, "--reviews", self.write("rendered-reviews.json", self.reviews(clip)))
                    self.assertEqual(0, verified.returncode, verified.stderr)

            rendered("sample")
            result = self.cli(*args, "--stage", "encoded")
            self.assertEqual(1, result.returncode)
            self.assertIn("requires --video", result.stderr)
            result = self.cli(*args, "--stage", "rough")
            self.assertEqual(0, result.returncode, result.stderr)
            evidence = json.loads(result.stdout)["evidence"]
            self.assertEqual({caption: files[caption]["sha256"]}, evidence["phone_review_files"])
            verdicts = self.reviews(evidence)
            self.assertNotIn(caption, verdicts["technical"]["editor_preview"]["active_inputs"])
            for name in (caption, "unrequested.srt"):
                bad = json.loads(Path(receipt).read_bytes())
                if name == caption:
                    del bad["files"][name]
                else:
                    bad["files"][name] = files[caption]
                invalid = self.cli(plan, "--stage", "rough", "--timing", timing,
                                   "--native-editor-receipt", self.write("bad-receipt.json", bad))
                self.assertEqual(1, invalid.returncode)
                self.assertIn("Native editor receipt must cover", invalid.stderr)
            verdicts["technical"]["editor_preview"]["native_revision"] = "r16"
            reviews = self.write("reviews.json", verdicts)
            result = self.cli(*args, "--stage", "rough", "--reviews", reviews)
            self.assertEqual(1, result.returncode)
            self.assertIn("confirm the live project-native revision", result.stderr)
            verdicts["technical"]["editor_preview"]["native_revision"] = "r17"
            self.write("reviews.json", verdicts)
            result = self.cli(*args, "--stage", "rough", "--reviews", reviews)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertTrue(json.loads(result.stdout)["independent_cut_verdicts_verified"])
            rendered("encoded")
            self.assertEqual(plan_sha, file_hash(Path(plan)))
            (original / "captions.srt").write_bytes(b"Revised captions")
            self.assertIn(f"{caption}: project-native input bytes changed", self.cli(*args, "--stage", "rough").stderr)
            refreshed = json.loads(Path(receipt).read_bytes())
            refreshed["files"][caption]["sha256"] = file_hash(original / "captions.srt")
            newer = self.write("newer.json", refreshed)
            self.assertIn("stale cut evidence", self.cli(plan, "--stage", "rough", "--timing", timing,
                                                         "--native-editor-receipt", newer, "--reviews", reviews).stderr)
            (original / "captions.srt").write_bytes((replacement / "captions.srt").read_bytes())
            (original / "board.txt").write_bytes(b"changed")
            result = self.cli(*args, "--stage", "rough", "--reviews", reviews)
            self.assertEqual(1, result.returncode)
            self.assertIn("input bytes changed", result.stderr)
            if os.name == "nt":
                link.rmdir()
            else:
                link.unlink()
            link_directory(replacement)
            result = self.cli(*args, "--stage", "rough", "--reviews", reviews)
            self.assertEqual(1, result.returncode)
            self.assertIn("input resolution changed", result.stderr)
