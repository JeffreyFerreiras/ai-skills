import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "skills/system-design-video/scripts"
sys.path.insert(0, str(SCRIPTS))
try:
    import cut_review
    import video_project
    from scene_bridge import file_hash
finally:
    sys.path.pop(0)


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
            "writer_id": "writer", "director_id": "director",
            "opening": {"mechanism": "cooperative cancellation", "action": "The laptop lid rises.",
                        "definition": {"line": 1, "quote": definition},
                        "objective": {"line": 2, "quote": objective},
                        "walkthrough": {"line": 3, "quote": walkthrough}},
            "comprehension_questions": {
                "actor": "Which work checks the cancellation signal?",
                "choice": "Why pass a remaining budget at each hop?",
                "consequence": "What happens to the next hop after the signal is checked?",
            },
            "laptop_intro": {"closed": "Closed lid on desk", "moving": "Lid visibly rotates on hinge",
                             "open": "Open screen displays request", "teaching_handoff": "Cut to request clocks"},
            "scenes": [{"id": identifier, "composition": composition, "action": action, "purpose": action}
                       for identifier, (composition, action) in shots.items()],
        }
        self.timing = {
            "opening": {"definition": [0, 3], "objective": [4, 7], "walkthrough": 10, "first_action": [0, 7]},
            "laptop_intro": [0, 2, 7, 10],
            "scenes": [{"id": scene["id"], "start": index, "end": index + 10, "action": [index, index + 7]}
                       for index, scene in zip(range(0, 60, 10), self.plan["scenes"])],
        }

    def write(self, name, value):
        path = self.project / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def cli(self, *args, command="cut-check", env=None):
        return subprocess.run([sys.executable, "-B", str(SCRIPTS / "video_project.py"), command, *args],
                              capture_output=True, text=True, timeout=30, env=env)

    def evidence(self, stage="encoded", frame_count=60):
        _, _, geometry, transitions, targeted = cut_review.check_timing(self.plan, self.timing, stage, frame_count)
        return {"candidate_digest": "current", "stage": stage, "phone_review_files": {},
                "media": {"frame_count": frame_count, "has_audio": self.plan["audio"] != "silent"},
                "holds_over_20_seconds": [], "timing": self.timing, "geometry_frames": geometry,
                "transition_windows": transitions, "targeted_checks": targeted}

    def reviews(self, evidence):
        # Synthetic verdicts exercise receipt validation, not perceptual approval.
        def verdict(role):
            return {"reviewer_id": role, "candidate_digest": evidence["candidate_digest"], "decision": "APPROVE"}

        opening = self.timing["opening"]
        scene_timing = {scene["id"]: scene for scene in self.timing["scenes"]}
        last = evidence["media"]["frame_count"] - 1
        return {
            "visual": {**verdict("visual"), "distinct_compositions_accepted": True,
                       "phone_size_inspected": True, "phone_review_files": evidence["phone_review_files"],
                       "hands_free_physical_laptop": True,
                       "laptop_intro": {
                           phase: {"frames": [frame], "observation": description}
                           for phase, frame, description in zip(cut_review.LAPTOP_PHASES,
                               self.timing.get("laptop_intro", []),
                               ("Only the top shell is visible against the desk.",
                                "A sliver of blue screen appears under the tilted lid.",
                                "The upright screen has a bright request icon in the center.",
                                "The desk gives way to a pair of clocks."))},
                       "layout_checks": [{"frames": [scene["start"]],
                                          "subject": "The orange request remains easy to follow.",
                                          "caption_area": "Native subtitles clear the rail and result.",
                                          "observation": "The clock and route balance across the frame."}
                                         for scene in self.timing["scenes"]],
                       "scenes": {scene["id"]: {"observed_composition_id": f"observed-{index}",
                                                "observed_composition": scene["composition"],
                                                "observed_action": scene["action"],
                                                "action_frames": scene_timing[scene["id"]]["action"],
                                                "teaching_contribution": scene["purpose"]}
                                  for index, scene in enumerate(self.plan["scenes"])}},
            "editorial": {**verdict("editorial"),
                          "progression": {"frames": [10, 47], "observation": "The failed request motivates the replay."},
                          "pacing": {"frames": [30, 39], "observation": "The budget remains readable during the handoff."},
                          "ending_or_handoff": {"frames": [50, 59], "observation": "The idle phone resolves the opening."}},
            "technical": {**verdict("technical"),
                          "targeted_checks": {identifier: {"frames": check["frames"], "observation": check["expected"]}
                                              for identifier, check in evidence.get("targeted_checks", {}).items()},
                          "geometry_checks": [{"frames": [frame], "observation": "Parallel edges have matching angles."}
                                              for frame in evidence["geometry_frames"]],
                          "transition_checks": [{"frames": frames, "observation": "Only one pin and one state label appear."}
                                                for frames in evidence["transition_windows"]]},
            "beginner": {**verdict("beginner"), "answered_before_brief": True, "opening_source": "heard_rendered_speech",
                         "definition": {"frames": opening["definition"],
                                        "observation": self.plan["opening"]["definition"]["quote"],
                                        "plain_language": "A running task can see that it should stop."},
                         "objective": {"frames": opening["objective"],
                                       "observation": "I expect to see how work learns the caller left."},
                         "first_action": {"frames": opening["first_action"],
                                          "observation": "The lid rises from shut to reveal the request."},
                         "walkthrough_handoff": {"frames": [opening["walkthrough"]],
                                                 "observation": "The shot cuts to the caller's clock."}},
            "playback": {**verdict("playback"), "coverage": "continuous_1x_picture_and_sound",
                         "played_frames": [0, last], "answered_before_brief": True,
                         "playback_observation": {"frames": [last - 4, last],
                                                  "observation": "The ending resolves without cutting off the voice."},
                         "narration_continuity": {"frames": [7, 12],
                                                  "observation": "The pause leads naturally into the clock example."},
                         "comprehension_answers": {
                             key: {"question": self.plan["comprehension_questions"][key],
                                   "frames": frames, "observation": answer}
                             for key, frames, answer in (
                                 ("actor", [30, 33], "Running work checks the signal."),
                                 ("choice", [34, 39], "Each hop then honors the same caller deadline."),
                                 ("consequence", [40, 47], "The next hop stays dark because the work stops."),
                             )
                         },
                         "sound_effects_accepted": True,
                         "sound_effects": [{"frames": [1, 4], "observation": "Lid motion has an audible hinge sound."}]},
        }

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

    def test_script_only_intro_and_off_timestamp_action_fail_the_rendered_sample_gate(self):
        evidence = self.evidence(stage="sample")
        verdicts = self.reviews(evidence)
        cut_review.check_reviews(self.plan, evidence, verdicts)

        verdicts["beginner"]["first_action"] = self.plan["opening"]["action"]
        with self.assertRaisesRegex(ValueError, "beginner first_action: expected an object"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts = self.reviews(evidence)
        for key, independent in (("definition", [1, 2]), ("objective", [6]),
                                 ("first_action", [1, 6]), ("walkthrough_handoff", [9, 10])):
            verdicts["beginner"][key]["frames"] = independent
        cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts["beginner"]["first_action"]["frames"] = [1]
        with self.assertRaisesRegex(ValueError, "distinct before and after"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts["beginner"]["first_action"]["frames"] = [12, 18]
        with self.assertRaisesRegex(ValueError, "first_action: cite its actual opening frames"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

        self.timing["opening"]["first_action"] = [0, 59]
        with self.assertRaisesRegex(ValueError, "show its result by the walkthrough handoff"):
            self.evidence(stage="sample")

    def test_final_approval_requires_complete_playback_and_brief_specific_listening(self):
        evidence = self.evidence()
        verdicts = self.reviews(evidence)
        verdicts["playback"]["played_frames"] = [0, 55]
        with self.assertRaisesRegex(ValueError, "first through the last frame"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts = self.reviews(evidence)
        del verdicts["playback"]["narration_continuity"]
        with self.assertRaisesRegex(ValueError, "assembled narration continuity"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts = self.reviews(evidence)
        verdicts["playback"]["comprehension_answers"]["choice"]["question"] = "Did it sound good?"
        with self.assertRaisesRegex(ValueError, "choice: answer the frozen question"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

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
        with self.assertRaisesRegex(ValueError, "frame indexes in the playable candidate"):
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
        verdicts = self.reviews(evidence)
        del verdicts["visual"]["phone_size_inspected"]
        with self.assertRaisesRegex(ValueError, "inspect playback at phone size"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts = self.reviews(evidence)
        del verdicts["visual"]["layout_checks"][0]["caption_area"]
        with self.assertRaisesRegex(ValueError, "phone layout.caption_area"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts = self.reviews(evidence)
        verdicts["visual"]["scenes"]["payoff"]["action_frames"] = [40, 47]
        with self.assertRaisesRegex(ValueError, "payoff: cite the visible before/after action"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

    def test_log_compaction_lesson_can_teach_with_one_stable_scene(self):
        # A simulated first viewing/listening of this topic, using no episode assets.
        words = ("Compaction keeps the latest value for each key.",
                 "Watch a cleaner remove an older value while keeping the newer one.",
                 "Our log stores two updates for the same key.")
        self.script.write_text("\n".join(words), encoding="utf-8")
        self.plan.update(format="lesson", scenes=[{
            "id": "log", "composition": "One aligned log strip",
            "action": "The cleaner takes out the older price and leaves the new price in place.",
            "purpose": "Show which state a replay can still recover.",
        }])
        self.plan["production_document"]["sha256"] = file_hash(self.script)
        del self.plan["laptop_intro"]
        self.plan["opening"].update(mechanism="log compaction", action="The older price card lifts out of the strip.")
        for index, key in enumerate(cut_review.OPENING_FIELDS):
            self.plan["opening"][key] = {"line": index + 1, "quote": words[index]}
        questions = {"actor": "Which process removes old prices?",
                     "choice": "Why keep the latest price for each key?",
                     "consequence": "What price can a replay recover afterward?"}
        self.plan["comprehension_questions"] = questions
        del self.timing["laptop_intro"]
        self.timing["scenes"] = [{"id": "log", "start": 0, "end": 60, "action": [30, 47]}]
        cut_review.check_plan(self.plan, self.project)
        evidence = self.evidence(stage="rough")
        verdicts = self.reviews(evidence)
        del verdicts["visual"]["distinct_compositions_accepted"]
        del verdicts["visual"]["laptop_intro"], verdicts["visual"]["hands_free_physical_laptop"]
        verdicts["visual"]["layout_checks"] = [{"frames": [31], "subject": "The orange older price moves up.",
                                                "caption_area": "The native subtitle overlay clears both prices.",
                                                "observation": "Both prices stay aligned and legible as one is removed."}]
        verdicts["beginner"]["definition"]["plain_language"] = "The log can discard a price that has since changed."
        verdicts["beginner"]["objective"]["observation"] = "I expect to see which price is kept."
        verdicts["beginner"]["first_action"]["observation"] = "An orange price card lifts out of the strip."
        verdicts["beginner"]["walkthrough_handoff"]["observation"] = "The strip gains two price entries for one key."
        verdicts["editorial"]["progression"]["observation"] = "The second price explains why the first can go."
        verdicts["editorial"]["pacing"]["observation"] = "Both values are readable before the older card lifts."
        verdicts["editorial"]["ending_or_handoff"]["observation"] = "Replay lands on the surviving price."
        for check in verdicts["technical"]["transition_checks"]:
            check["observation"] = "The same price key is legible across the opening-to-example transition."
        del verdicts["playback"]["sound_effects"], verdicts["playback"]["sound_effects_accepted"]
        verdicts["playback"]["narration_continuity"]["observation"] = "The pause before the two-price example sounds natural."
        verdicts["playback"]["playback_observation"]["observation"] = "The last spoken price matches the remaining card."
        verdicts["playback"]["comprehension_answers"] = {
            key: {"question": questions[key], "frames": frames, "observation": answer}
            for key, frames, answer in (
                ("actor", [30, 33], "The log cleaner removes the old price."),
                ("choice", [34, 39], "The retained entry is enough to recover the current price."),
                ("consequence", [40, 47], "Replay can recover the newer price for that key."),
            )
        }
        cut_review.check_reviews(self.plan, evidence, verdicts)

        self.plan["sound_effects_required"] = True
        with self.assertRaisesRegex(ValueError, "sound-effects pass"):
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
            "first-roof": {"kind": "geometry", "expected": "Roof edges are parallel.", "include_in_sample": True},
            "return-roof": {"kind": "geometry", "expected": "The returning icon keeps parallel roof edges.",
                            "include_in_sample": False},
            "pin-handoff": {"kind": "transition", "expected": "Only one request pin remains visible.",
                            "include_in_sample": False},
        }
        self.timing["targeted_checks"] = {"first-roof": [8], "pin-handoff": [24, 28]}

        with self.assertRaisesRegex(ValueError, "timing.*missing planned check IDs: return-roof"):
            self.evidence()

        self.timing["targeted_checks"]["return-roof"] = [35]
        self.assertEqual([35], self.evidence(stage="rough")["targeted_checks"]["return-roof"]["frames"])
        self.timing["targeted_checks"] = {"first-roof": [8]}
        self.assertEqual({"first-roof"}, set(self.evidence(stage="sample")["targeted_checks"]))

    def test_technical_review_must_match_each_planned_id_and_its_frames(self):
        self.plan["targeted_checks"] = {
            "pin-handoff": {"kind": "transition", "expected": "Only one request pin remains visible.",
                            "include_in_sample": False},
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
        verdicts["beginner"]["opening_source"] = "read_rendered_picture"
        verdicts["playback"]["coverage"] = "continuous_1x_picture"
        cut_review.check_reviews(self.plan, evidence, verdicts)

    def test_approval_requires_independent_laptop_observations_and_unprimed_first_responses(self):
        evidence = self.evidence()
        verdicts = self.reviews(evidence)
        phases = verdicts["visual"]["laptop_intro"]
        phases["moving"]["observation"] = self.plan["laptop_intro"]["moving"]
        cut_review.check_reviews(self.plan, evidence, verdicts)
        phases["moving"] = self.plan["laptop_intro"]["moving"]
        with self.assertRaisesRegex(ValueError, "laptop moving: expected an object"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        phases["moving"] = {"frames": [7], "observation": "The screen is partly visible under the raised lid."}
        with self.assertRaisesRegex(ValueError, "actual phase frame"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        for role in ("beginner", "playback"):
            verdicts = self.reviews(evidence)
            verdicts[role]["answered_before_brief"] = False
            with self.subTest(role=role), self.assertRaisesRegex(ValueError, "first response before the brief"):
                cut_review.check_reviews(self.plan, evidence, verdicts)

    def test_visual_qc_is_dedicated_but_technical_and_editorial_can_share(self):
        evidence = self.evidence()
        verdicts = self.reviews(evidence)
        verdicts["technical"]["reviewer_id"] = verdicts["editorial"]["reviewer_id"]
        cut_review.check_reviews(self.plan, evidence, verdicts)
        verdicts["technical"]["reviewer_id"] = verdicts["visual"]["reviewer_id"]
        with self.assertRaisesRegex(ValueError, "Visual QC and technical"):
            cut_review.check_reviews(self.plan, evidence, verdicts)

    def test_sound_mode_requires_a_timecoded_observation_of_the_intended_sound(self):
        self.plan.update(audio="sound", format="lesson")
        evidence = self.evidence(stage="sample")
        verdicts = self.reviews(evidence)
        verdicts["beginner"]["opening_source"] = "read_rendered_picture"
        playback = verdicts["playback"]
        playback["playback_observation"]["observation"] = "The screen changes at the handoff."
        with self.assertRaisesRegex(ValueError, "audible content"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        playback["audible_content"] = {"heard_expected_sound": False, "frames": [1, 4],
                                       "observation": "I heard silence as the lid opened."}
        with self.assertRaisesRegex(ValueError, "hear the sound"):
            cut_review.check_reviews(self.plan, evidence, verdicts)
        playback["audible_content"].update(heard_expected_sound=True, observation="I heard the hinge click as the lid rose.")
        cut_review.check_reviews(self.plan, evidence, verdicts)

    def test_rough_editor_requires_live_snapshot_and_in_order_observations(self):
        (self.project / "active").mkdir()
        self.script = self.script.rename(self.project / "active" / "script.txt")
        self.plan["production_document"]["path"] = r".\active\script.txt"
        self.plan["phone_review_files"] = {"rough": [r"active\captions.srt"]}
        plan = self.write("cut-plan.json", self.plan)
        timing = self.write("timing.json", self.timing)
        editor = {"timeline": r"active\timeline.json", "sequence": "Lesson", "source_files": [r".\active\scene.py"],
                  "audio_files": [r"active\mix.wav"], "other_inputs": [], "fps": 10, "frame_count": 60}
        for name in ("timeline.json", "scene.py", "mix.wav", "captions.srt"):
            (self.project / "active" / name).write_bytes(b"simulated editor input")
        if os.name == "nt" and (self.project / "ACTIVE/TIMELINE.JSON").exists():
            editor["timeline"] = r".\ACTIVE\TIMELINE.JSON"
        scope = ["cut-plan.json", "timing.json", "active/script.txt", "active/timeline.json", "active/scene.py",
                 "active/mix.wav", "active/captions.srt"]
        def freeze(paths):
            manifest = video_project.snapshot(self.project, paths, {"rough_editor": editor})
            self.write("snapshot.json", manifest)
            return manifest["digest"]

        args = (plan, "--stage", "rough", "--editor-snapshot", str(self.project / "snapshot.json"), "--timing", timing)
        for missing in scope:
            freeze([p for p in scope if p != missing])
            with self.subTest(missing=missing):
                self.assertIn("missing from snapshot", self.cli(*args).stderr)
        digest = freeze(scope)
        result = self.cli(*args)
        self.assertEqual(0, result.returncode, result.stderr)
        evidence = json.loads(result.stdout)["evidence"]
        self.assertEqual(digest, evidence["editor_snapshot_digest"])
        self.assertEqual("active/timeline.json", evidence["editor_timeline"])
        self.assertNotIn("samples", evidence)
        self.assertEqual(0.7, evidence["editor_frame_seconds"]["7"])
        verdicts = self.reviews(evidence)
        verdicts["beginner"]["opening_source"] = "heard_editor_speech"
        observations = [{"frames": [0, 7], "observation": "The lid rises as the explanation starts."},
                        {"frames": [50, 59], "observation": "The answer arrives after the caller leaves."}]
        verdicts["playback"]["editor_playback"] = {"fps": 10, "frame_count": 60, "timeline": "./active/timeline.json",
                                                  "sequence": "Lesson",
                                                  "observations": list(reversed(observations))}
        reviews = self.write("reviews.json", verdicts)
        self.assertIn("in playback order", self.cli(*args, "--reviews", reviews).stderr)
        verdicts["playback"]["editor_playback"]["observations"] = observations
        self.write("reviews.json", verdicts)
        self.assertTrue(json.loads(self.cli(*args, "--reviews", reviews).stdout)["cut_review_records_valid"])
        final_args = ["encoded" if arg == "rough" else arg for arg in args]
        self.assertIn("only available for rough", self.cli(*final_args, "--reviews", reviews).stderr)
        (self.project / "active/mix.wav").write_bytes(b"revised mix")
        self.assertIn("previous evidence is stale", self.cli(*args, "--reviews", reviews).stderr)
        freeze(scope)
        self.assertIn("stale cut evidence", self.cli(*args, "--reviews", reviews).stderr)

        self.plan["audio"] = "silent"
        self.write("cut-plan.json", self.plan)
        freeze(scope)
        evidence = json.loads(self.cli(*args).stdout)["evidence"]
        self.assertTrue(evidence["media"]["has_audio"])
        for receipt in verdicts.values():
            receipt["candidate_digest"] = evidence["candidate_digest"]
        verdicts["beginner"]["opening_source"] = "read_editor_picture"
        self.write("reviews.json", verdicts)
        self.assertIn("sound-enabled silence check", self.cli(*args, "--reviews", reviews).stderr)
        verdicts["playback"]["silence_check"] = {"frames": [0, 59], "confirmed_silent": True,
                                                "observation": "Simulated listening: no sound across both joins."}
        self.write("reviews.json", verdicts)
        self.assertTrue(json.loads(self.cli(*args, "--reviews", reviews).stdout)["cut_review_records_valid"])

    def test_native_rough_review_binds_the_live_link_and_declared_inputs(self):
        fixture = self.project
        self.project = fixture / "project"
        self.project.mkdir()
        target = fixture / "editor-assets"
        target.mkdir()
        link = self.project / "active"

        def link_to(directory):
            if os.name == "nt":
                subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(directory)],
                               check=True, capture_output=True, timeout=10)
            else:
                link.symlink_to(directory, target_is_directory=True)

        def unlink():
            if os.name == "nt":
                link.rmdir()
            else:
                link.unlink()

        link_to(target)
        self.addCleanup(unlink)
        self.script.rename(self.project / "script.txt")
        self.plan["phone_review_files"] = {"rough": ["active/captions.srt"]}
        editor = {"timeline": "active/timeline.json", "sequence": "Lesson", "fps": 10, "frame_count": 60,
                  "source_files": ["active/scene.py"], "audio_files": ["active/mix.wav"], "other_inputs": ["active/cue.txt"]}
        for name in ("timeline.json", "captions.srt", "scene.py", "mix.wav", "cue.txt"):
            (target / name).write_bytes(name.encode())
        self.timing["rough_editor"] = editor
        plan = self.write("cut-plan.json", self.plan)
        timing = self.write("timing.json", self.timing)
        names = ["cut-plan.json", "timing.json", "script.txt", *[f"active/{p.name}" for p in target.iterdir()]]
        files = {name: {"resolved": str((self.project / name).resolve()), "sha256": file_hash(self.project / name)}
                 for name in names}
        receipt = {"project": str(self.project), "files": files}
        frozen_plan_sha256 = file_hash(Path(plan))
        planned = self.cli(plan, "--stage", "plan")
        self.assertEqual(0, planned.returncode, planned.stderr)

        def review_rendered(stage, tone):
            # Media checks use actual files; reviewer observations are simulated.
            with self.subTest(stage=stage):
                ffmpeg, ffprobe = self.media_tools()
                video = self.project / f"{stage}.mp4"
                subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=96x96:rate=10:duration=6",
                                "-f", "lavfi", "-i", f"sine=frequency={tone}:duration=6",
                                "-c:v", "mpeg4", str(video)], check=True, timeout=30)
                rendered = (plan, "--stage", stage, "--video", str(video), "--timing", timing,
                            "--ffmpeg", ffmpeg, "--ffprobe", ffprobe)
                capture = self.cli(*rendered)
                self.assertEqual(0, capture.returncode, capture.stderr)
                clip = json.loads(capture.stdout)["evidence"]
                self.assertEqual(file_hash(video), clip["video_sha256"])
                self.assertEqual({}, clip["phone_review_files"])
                approved = self.cli(*rendered, "--reviews", self.write(f"{stage}-reviews.json", self.reviews(clip)))
                self.assertEqual(0, approved.returncode, approved.stderr)
                self.assertTrue(json.loads(approved.stdout)["cut_review_records_valid"])
                if stage == "sample":
                    rendered_rough = [("rough" if value == "sample" else value) for value in rendered]
                    self.assertIn("Linked artifacts are unsupported", self.cli(*rendered_rough).stderr)

        review_rendered("sample", 440)
        args = (plan, "--stage", "rough", "--timing", timing, "--native-editor-receipt", self.write("native.json", receipt))
        pending = self.cli(*args)
        self.assertEqual(0, pending.returncode, pending.stderr)
        evidence = json.loads(pending.stdout)["evidence"]
        self.assertEqual(video_project.digest(receipt), evidence["editor_snapshot_digest"])
        self.assertEqual({"active/captions.srt": file_hash(target / "captions.srt")}, evidence["phone_review_files"])
        verdicts = self.reviews(evidence)
        verdicts["beginner"]["opening_source"] = "heard_editor_speech"
        verdicts["playback"]["editor_playback"] = {
            "timeline": editor["timeline"], "sequence": "Lesson", "fps": 10, "frame_count": 60,
            "observations": [{"frames": [0, 7], "observation": "Simulated editor review of the opening."},
                             {"frames": [50, 59], "observation": "Simulated editor review of the ending."}]}
        reviews = self.write("reviews.json", verdicts)
        approved = self.cli(*args, "--reviews", reviews)
        self.assertEqual(0, approved.returncode, approved.stderr)
        self.assertTrue(json.loads(approved.stdout)["cut_review_records_valid"])
        review_rendered("encoded", 550)
        self.assertEqual(frozen_plan_sha256, file_hash(Path(plan)))
        with self.assertRaisesRegex(ValueError, "Linked paths are unsupported"):
            video_project.snapshot(self.project, names, {"rough_editor": editor})
        encoded = ["encoded" if arg == "rough" else arg for arg in args]
        self.assertIn("requires rough review", self.cli(*encoded).stderr)
        self.assertIn("playable --video is required", self.cli(plan, "--stage", "encoded", "--timing", timing).stderr)
        for omitted in names:
            with self.subTest(omitted=omitted):
                incomplete = {name: entry for name, entry in files.items() if name != omitted}
                self.write("native.json", {**receipt, "files": incomplete})
                self.assertNotEqual(0, self.cli(*args, "--reviews", reviews).returncode)
        self.write("native.json", receipt)
        other_target = fixture / "other-assets"
        shutil.copytree(target, other_target)
        (target / "mix.wav").write_bytes(b"changed mix")
        self.assertIn("stale native editor input", self.cli(*args, "--reviews", reviews).stderr)
        unlink()
        link_to(other_target)
        self.assertIn("native editor input resolution changed", self.cli(*args, "--reviews", reviews).stderr)

    def media_tools(self):
        ffmpeg = os.environ.get("CUT_TEST_FFMPEG") or shutil.which("ffmpeg")
        ffprobe = os.environ.get("CUT_TEST_FFPROBE") or shutil.which("ffprobe")
        if not ffmpeg or not ffprobe:
            self.skipTest("FFmpeg and FFprobe are required for encoded binding")
        return ffmpeg, ffprobe

    def test_trackless_final_can_use_picture_only_but_cannot_hide_a_sound_stream(self):
        ffmpeg, ffprobe = self.media_tools()
        self.plan.update(format="visual-study", audio="silent",
                         scenes=[{"id": "study", "composition": "black then white", "action": "Cut to white",
                                  "purpose": "Compare tones"}])
        self.plan["scenes"].insert(0, {"id": "dark", "composition": "dark field", "action": "Black cuts to white",
                                       "purpose": "Establish darkness before comparing tones"})
        self.timing["scenes"] = [{"id": "dark", "start": 0, "end": 10, "action": [9, 10]},
                                 {"id": "study", "start": 10, "end": 60, "action": [9, 10]}]
        file = self.project / "held.mp4"
        source = ("color=black:size=96x96:rate=10:duration=1[a];"
                  "color=white:size=96x96:rate=10:duration=5[b];[a][b]concat=n=2:v=1:a=0")
        encode = [ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", source]
        subprocess.run([*encode, "-c:v", "libx264", "-qp", "0", str(file)], check=True, timeout=30)
        timing = self.write("timing.json", self.timing)
        args = (self.write("plan.json", self.plan), "--stage", "encoded", "--video", str(file),
                "--timing", timing, "--ffmpeg", ffmpeg, "--ffprobe", ffprobe)
        result = self.cli(*args)
        self.assertEqual(0, result.returncode, result.stderr)
        evidence = json.loads(result.stdout)["evidence"]
        self.assertEqual([], evidence["media"]["audio_streams"])
        verdicts = self.reviews(evidence)
        del verdicts["beginner"]
        verdicts["playback"]["coverage"] = "continuous_1x_picture"
        verdicts["playback"]["playback_observation"]["observation"] = "The black frame cuts to a steady white field."
        for key in ("narration_continuity", "comprehension_answers", "sound_effects_accepted", "sound_effects"):
            del verdicts["playback"][key]
        verdicts["editorial"]["progression"]["observation"] = "A single cut replaces black with white."
        verdicts["editorial"]["pacing"]["observation"] = "The white hold leaves time to assess the contrast."
        verdicts["editorial"]["ending_or_handoff"]["observation"] = "The white field holds to the end."
        verdicts["technical"]["transition_checks"][0]["observation"] = "The black field gives way to white at the join."
        verdicts["visual"]["layout_checks"] = [verdicts["visual"]["layout_checks"][0]]
        verdicts["visual"]["layout_checks"][0]["frames"] = [9, 10]
        for layout in verdicts["visual"]["layout_checks"]:
            layout.update(subject="The full-frame test field.", caption_area="This visual study has no text.",
                          observation="The field reaches every edge.")
        reviews = self.write("reviews.json", verdicts)
        self.assertTrue(json.loads(self.cli(*args, "--reviews", reviews).stdout)["cut_review_records_valid"])
        for action, message in (([8, 10], "exact cut"), ([10, 16], "repeats identical frames")):
            self.timing["scenes"][1]["action"] = action
            self.write("timing.json", self.timing)
            self.assertIn(message, self.cli(*args).stderr)
        self.timing["scenes"][1]["action"] = [9, 10]
        self.write("timing.json", self.timing)
        subprocess.run([*encode, "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
                        "-c:v", "libx264", "-qp", "0", str(file)], check=True, timeout=30)
        def bind_current_file():
            current = json.loads(self.cli(*args).stdout)["evidence"]
            self.assertTrue(current["media"]["has_audio"])
            for receipt in verdicts.values():
                receipt["candidate_digest"] = current["candidate_digest"]
            self.write("reviews.json", verdicts)
            return current

        bind_current_file()
        self.assertIn("listening is pending", self.cli(*args, "--reviews", reviews).stderr)
        verdicts["playback"]["coverage"] = "continuous_1x_picture_and_sound"
        self.write("reviews.json", verdicts)
        self.assertIn("sound-enabled silence check", self.cli(*args, "--reviews", reviews).stderr)
        subprocess.run([*encode, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=6",
                        "-c:v", "libx264", "-qp", "0", str(file)], check=True, timeout=30)
        self.assertIn("stale cut evidence", self.cli(*args, "--reviews", reviews).stderr)
        bind_current_file()
        verdicts["playback"]["silence_check"] = {"confirmed_silent": True, "frames": [0, 59],
                                                "observation": "Simulated listening: no audible sound at any point."}
        self.write("reviews.json", verdicts)
        self.assertTrue(json.loads(self.cli(*args, "--reviews", reviews).stdout)["cut_review_records_valid"])
        spec = video_project.read_json(SCRIPTS.parent / "assets/reference-video.json")
        spec["profile"].update(width=96, height=96, fps=10, duration_seconds=6, narrated=False)
        spec["scenes"][-1]["end"] = 6
        probe = (self.write("video-spec.json", spec), str(file), "--ffmpeg", ffmpeg, "--ffprobe", ffprobe)
        default = self.cli(*probe, command="media-probe")
        self.assertEqual(1, default.returncode)
        self.assertIn("Could not measure encoded loudness", json.loads(default.stdout)["errors"][0])
        explicit = self.cli(*probe, "--silent-brief", command="media-probe")
        self.assertEqual(0, explicit.returncode, explicit.stderr)
        diagnostics = json.loads(explicit.stdout)
        self.assertEqual("-inf", diagnostics["loudness"][0]["input"]["input_i"])
        self.assertIn("perceptual listening", diagnostics["pending"])
        silent_source = "anullsrc=r=48000:cl=mono:d=6"
        for alternate in ("sine=frequency=440:duration=6", silent_source):
            subprocess.run([*encode, "-f", "lavfi", "-i", silent_source, "-f", "lavfi", "-i", alternate,
                            "-map", "0:v", "-map", "1:a", "-map", "2:a",
                            "-c:v", "libx264", "-qp", "0", str(file)], check=True, timeout=30)
            current = bind_current_file()
            self.assertEqual([1, 2], current["media"]["audio_streams"])
            self.assertIn("each probed audio stream index", self.cli(*args, "--reviews", reviews).stderr)
        silence = verdicts["playback"].pop("silence_check")
        for indexes in (("1",), ("0", "1"), ("1", "2", "3")):
            verdicts["playback"]["silence_checks"] = dict.fromkeys(indexes, silence)
            self.write("reviews.json", verdicts)
            self.assertIn("each probed audio stream index", self.cli(*args, "--reviews", reviews).stderr)
        alternate_check = dict(silence, frames=[1, 59], observation="Simulated listening to the alternate track.")
        verdicts["playback"]["silence_checks"] = {"1": silence, "2": alternate_check}
        self.write("reviews.json", verdicts)
        self.assertIn("complete sound-enabled playback", self.cli(*args, "--reviews", reviews).stderr)
        alternate_check["frames"] = [0, 59]
        self.write("reviews.json", verdicts)
        self.assertTrue(json.loads(self.cli(*args, "--reviews", reviews).stdout)["cut_review_records_valid"])
        self.plan["format"] = "lesson"
        self.write("plan.json", self.plan)
        self.assertIn("repeats identical frames", self.cli(*args).stderr)

    def test_split_sample_binds_each_excerpt_and_its_own_checks(self):
        ffmpeg, ffprobe = self.media_tools()
        self.plan["sample_excerpts"] = {"opening": "intro.mp4", "secondary": "handoff.mp4"}
        self.plan["targeted_checks"] = {"handoff": {"kind": "transition", "expected": "Only one pin is visible.",
                                                    "include_in_sample": True, "sample_excerpt": "secondary"}}
        for name, fps in (("intro", 10), ("handoff", 20)):
            video = self.project / f"{name}.mp4"
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=96x96:rate={fps}:duration=6",
                            "-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-c:v", "mpeg4", str(video)],
                           check=True, timeout=30)
        args = (self.write("plan.json", self.plan), "--stage", "sample", "--video", str(self.project / "intro.mp4"),
                "--timing", self.write("timing.json", self.timing), "--ffmpeg", ffmpeg, "--ffprobe", ffprobe)
        self.assertIn("secondary-timing", self.cli(*args).stderr)
        args += ("--secondary-timing", self.write("second.json", {"targeted_checks": {"handoff": [18, 23]}}))
        result = self.cli(*args)
        self.assertEqual(0, result.returncode, result.stderr)
        sample = json.loads(result.stdout)["evidence"]
        excerpts = sample["excerpts"]
        self.assertEqual(0.9, excerpts["secondary"]["samples"]["18"]["seconds"])
        self.assertEqual(file_hash(self.project / "handoff.mp4"), excerpts["secondary"]["video_sha256"])
        reviews = {key: self.reviews(e) for key, e in excerpts.items()}
        del reviews["secondary"]["beginner"], reviews["secondary"]["visual"]["laptop_intro"]
        for records in reviews.values():
            for receipt in records.values():
                receipt["sample_digest"] = sample["candidate_digest"]
        current = self.write("reviews.json", reviews)
        self.assertTrue(json.loads(self.cli(*args, "--reviews", current).stdout)["cut_review_records_valid"])
        reviews["secondary"]["playback"]["sample_digest"] = "previous-sample"
        self.write("reviews.json", reviews)
        self.assertIn("stale combined sample digest", self.cli(*args, "--reviews", current).stderr)
        reviews["secondary"]["playback"]["sample_digest"] = sample["candidate_digest"]
        self.write("reviews.json", {"opening": reviews["opening"]})
        self.assertIn("both opening and secondary", self.cli(*args, "--reviews", current).stderr)
        reviews["secondary"]["technical"]["targeted_checks"]["handoff"]["frames"] = [9, 11]
        self.write("reviews.json", reviews)
        self.assertIn("reviewer frames must match", self.cli(*args, "--reviews", current).stderr)

        # Two visual-study excerpts compare pacing without a geometry or transition assignment.
        self.plan.update(format="visual-study", scope="sample", targeted_checks={},
                         phone_review_files={"secondary": ["overlay.srt"]})
        self.write("plan.json", self.plan)
        self.write("second.json", {})
        overlay = self.project / "overlay.srt"
        overlay.write_text("1\n00:00:01,000 --> 00:00:02,000\nShort line\n", encoding="utf-8")
        sample = json.loads(self.cli(*args).stdout)["evidence"]
        self.assertEqual({}, sample["excerpts"]["opening"]["phone_review_files"])
        self.assertEqual({"overlay.srt": file_hash(overlay)}, sample["excerpts"]["secondary"]["phone_review_files"])
        reviews = {key: self.reviews(e) for key, e in sample["excerpts"].items()}
        for records in reviews.values():
            del records["technical"], records["beginner"]
            for receipt in records.values():
                receipt["sample_digest"] = sample["candidate_digest"]
        self.write("reviews.json", reviews)
        self.assertTrue(json.loads(self.cli(*args, "--reviews", current).stdout)["cut_review_records_valid"])
        overlay.write_text("1\n00:00:01,000 --> 00:00:05,000\nTwo lines\nover the subject\n", encoding="utf-8")
        changed = json.loads(self.cli(*args).stdout)["evidence"]
        self.assertEqual(sample["excerpts"]["opening"], changed["excerpts"]["opening"])
        self.assertNotEqual(sample["candidate_digest"], changed["candidate_digest"])
        self.assertIn("stale", self.cli(*args, "--reviews", current).stderr)

    def test_rendered_opening_compares_the_reviewers_own_frame_pair(self):
        ffmpeg, ffprobe = self.media_tools()
        self.plan["format"] = "lesson"
        video = self.project / "opening-hold.mp4"
        source = ("color=black:size=96x96:rate=10:duration=0.4[a];"
                  "testsrc2=size=96x96:rate=10:duration=5.6[b];[a][b]concat=n=2:v=1:a=0")
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", source, "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=6", "-c:v", "libx264", "-qp", "0", str(video)],
                       check=True, timeout=30)
        plan = self.write("plan.json", self.plan)
        timing = self.write("timing.json", self.timing)
        for stage in ("sample", "rough", "encoded"):
            with self.subTest(stage=stage):
                args = (plan, "--stage", stage, "--video", str(video), "--timing", timing,
                        "--ffmpeg", ffmpeg, "--ffprobe", ffprobe)
                pending = self.cli(*args)
                self.assertEqual(0, pending.returncode, pending.stderr)
                evidence = json.loads(pending.stdout)["evidence"]
                self.assertNotEqual(evidence["samples"]["0"]["sha256"], evidence["samples"]["7"]["sha256"])
                verdicts = self.reviews(evidence)
                action = verdicts["beginner"]["first_action"]
                action["frames"] = [1, 2]
                blocked = self.cli(*args, "--reviews", self.write("reviews.json", verdicts))
                self.assertEqual(1, blocked.returncode)
                self.assertIn("opening action frames show identical pictures", blocked.stderr)
                action.update(frames=[2, 5], observation="The black field gives way to the test pattern.")
                approved = self.cli(*args, "--reviews", self.write("reviews.json", verdicts))
                self.assertEqual(0, approved.returncode, approved.stderr)
                output = json.loads(approved.stdout)
                self.assertTrue(output["cut_review_records_valid"])
                self.assertEqual(evidence["candidate_digest"], output["evidence"]["candidate_digest"])

    def test_cli_binds_real_decoded_timestamps_and_keeps_unreviewed_evidence_pending(self):
        ffmpeg, ffprobe = self.media_tools()
        video = self.project / "cut.mp4"
        self.plan["targeted_checks"] = {
            "roof": {"kind": "geometry", "expected": "屋根の線は平行です。📐", "include_in_sample": False},
            "join": {"kind": "transition", "expected": "Only one request pin remains visible.",
                     "include_in_sample": False},
        }
        self.timing["targeted_checks"] = {"roof": [15], "join": [18, 23]}
        self.timing["geometry_frames"] = [35]
        encode = [ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i"]
        audio = ["-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-c:v", "mpeg4"]
        subprocess.run([*encode, "testsrc2=size=96x96:rate=10:duration=6", *audio, str(video)], check=True, timeout=30)
        args = (self.write("plan.json", self.plan), "--stage", "encoded", "--video", str(video),
                "--timing", self.write("timing.json", self.timing), "--ffmpeg", ffmpeg, "--ffprobe", ffprobe)
        result = self.cli(*args, env={**os.environ, "PYTHONIOENCODING": "cp1252:strict"})
        self.assertEqual(0, result.returncode, result.stderr)
        output = json.loads(result.stdout)
        self.assertFalse(output["cut_review_records_valid"])
        evidence = output["evidence"]
        self.assertEqual("屋根の線は平行です。📐", evidence["targeted_checks"]["roof"]["expected"])
        self.assertEqual(file_hash(video), evidence["video_sha256"])
        self.assertEqual(0.7, evidence["samples"]["7"]["seconds"])
        self.assertEqual(5.9, evidence["samples"]["59"]["seconds"])
        self.assertEqual([18, 23], evidence["targeted_checks"]["join"]["frames"])
        self.assertNotIn([19, 21], evidence["transition_windows"])
        self.assertEqual([15], evidence["targeted_checks"]["roof"]["frames"])
        self.assertEqual(1.5, evidence["samples"]["15"]["seconds"])
        self.assertEqual([1.8, 1.9, 2.0, 2.1, 2.2, 2.3],
                         [evidence["samples"][str(frame)]["seconds"] for frame in range(18, 24)])
        reviews_path = self.write("reviews.json", self.reviews(evidence))
        result = self.cli(*args, "--reviews", reviews_path)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertTrue(json.loads(result.stdout)["cut_review_records_valid"])
        revised = self.project / "revised.mp4"
        subprocess.run([ffmpeg, "-v", "error", "-i", str(video), "-f", "lavfi", "-i",
                        "sine=frequency=550:duration=6", "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                        str(revised)], check=True, timeout=30)
        revised_args = [str(revised) if arg == str(video) else arg for arg in args]
        result = self.cli(*revised_args, "--reviews", reviews_path)
        self.assertEqual(1, result.returncode)
        self.assertIn("stale cut evidence", result.stderr)
        subprocess.run([*encode, "color=black:size=96x96:rate=10:duration=6", *audio, "-y", str(video)],
                       check=True, timeout=30)
        result = self.cli(*args)
        self.assertEqual(1, result.returncode)
        self.assertIn("repeats identical frames", result.stderr)
