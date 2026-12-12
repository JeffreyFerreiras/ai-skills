from pathlib import Path
import json

from graph_engine.execution import (
    CLASS_ASSIGNMENTS, SIZE_ASSIGNMENTS, assignment_for, build_execution_plan,
    reconstruct_execution_plan, validate_model_assignment, validate_new_plan_assignment,
)
from unittest.mock import patch
from graph_engine.hosts import (
    CURRENT_CATALOG_REVISIONS, DEFAULT_HOST, dispatch_weight_for, known_hosts,
    resolve_assignment, supported_dispatch_weights, selected_dispatch_model, MUSE_MODEL,
    SUPPORTED_CATALOG_REVISIONS,
)
from graph_engine.ids import stable_id
from graph_engine.planner import validate_fanout_ordering, effective_role_capabilities, planned_role_capabilities

from tests.test_support import TaskCase


EXPECTED_SIZE_ASSIGNMENTS = {
    "small": {
        "impact_mapper": ("gpt-5.6-luna", "max"),
        "advisory_reviewer": ("gpt-5.6-luna", "max"),
        "tech_lead": ("gpt-5.6-sol", "medium"),
        "architect": ("gpt-5.6-sol", "medium"),
        "senior_engineer": ("gpt-5.6-luna", "max"),
        "code_reviewer": ("gpt-5.6-luna", "max"),
        "test_engineer": ("gpt-5.6-luna", "max"),
        "audio_realtime_specialist": ("gpt-5.6-luna", "max"),
        "ios_platform_specialist": ("gpt-5.6-luna", "max"),
        "release_operations_reviewer": ("gpt-5.6-sol", "medium"),
        "security_reviewer": ("gpt-5.6-sol", "high"),
        "supervisor": ("primary-thread", "inherited"),
    },
    "medium": {
        "impact_mapper": ("gpt-5.6-luna", "max"),
        "advisory_reviewer": ("gpt-5.6-sol", "medium"),
        "tech_lead": ("gpt-5.6-sol", "medium"),
        "architect": ("gpt-5.6-sol", "high"),
        "senior_engineer": ("gpt-5.6-sol", "medium"),
        "code_reviewer": ("gpt-5.6-sol", "high"),
        "test_engineer": ("gpt-5.6-luna", "max"),
        "audio_realtime_specialist": ("gpt-5.6-sol", "high"),
        "ios_platform_specialist": ("gpt-5.6-sol", "high"),
        "release_operations_reviewer": ("gpt-5.6-sol", "high"),
        "security_reviewer": ("gpt-5.6-sol", "high"),
        "supervisor": ("primary-thread", "inherited"),
    },
    "large": {
        "impact_mapper": ("gpt-5.6-luna", "max"),
        "advisory_reviewer": ("gpt-5.6-sol", "high"),
        "tech_lead": ("gpt-5.6-sol", "high"),
        "architect": ("gpt-5.6-sol", "xhigh"),
        "senior_engineer": ("gpt-5.6-sol", "high"),
        "code_reviewer": ("gpt-5.6-sol", "xhigh"),
        "test_engineer": ("gpt-5.6-sol", "high"),
        "audio_realtime_specialist": ("gpt-5.6-sol", "high"),
        "ios_platform_specialist": ("gpt-5.6-sol", "high"),
        "release_operations_reviewer": ("gpt-5.6-sol", "high"),
        "security_reviewer": ("gpt-5.6-sol", "xhigh"),
        "supervisor": ("primary-thread", "inherited"),
    },
}


class PlannerUnitTests(TaskCase):
    def test_only_direct_design_inherits_task_approved_mapper_reads(self):
        policy = json.loads(self.policy_bytes)
        task = self.task_v2()
        mapper_only = [
            policy["role_capabilities"]["impact_mapper"][0],
            policy["role_capabilities"]["impact_mapper"][1],
        ]
        lead_write = policy["role_capabilities"]["tech_lead"][-1]
        writer_command = policy["role_capabilities"]["senior_engineer"][-1]
        policy["role_capabilities"]["tech_lead"].remove(mapper_only[0])
        task["authority"]["capabilities"] = [*mapper_only, lead_write, writer_command]
        plan = build_execution_plan("RUN-1", task)
        actual = planned_role_capabilities(policy, task, "tech_lead", plan)
        self.assertCountEqual(actual, [*mapper_only, lead_write])
        legacy = dict(plan)
        del legacy["design_workflow_version"]
        self.assertEqual(planned_role_capabilities(policy, task, "tech_lead", legacy), [lead_write])
        self.assertEqual(planned_role_capabilities(policy, task, "impact_mapper", plan),
                         planned_role_capabilities(policy, task, "impact_mapper", legacy))

    def test_terra_selections_cover_native_assignments_without_delegation_weights(self):
        for host in ("codex", "codex-astra"):
            for effort in ("low", "medium", "high", "xhigh", "max", "ultra"):
                with self.subTest(host=host, effort=effort):
                    pair = {"model": "gpt-6.1-terra", "reasoning_effort": effort}
                    task = self.task_v2()
                    task["model_overrides"] = {key: dict(pair) for key in (
                        "tech_lead", "senior_engineer", "impact_mapper", "supervisor_recommendation",
                        "publication_assignment", "simplification_assignment",
                    )}
                    plan = build_execution_plan("RUN-1", task, host=host)
                    self.assertEqual(plan["catalog_revision"], CURRENT_CATALOG_REVISIONS[host])
                    self.assertEqual(plan["model_options"]["gpt-6.1-terra"],
                                     ["low", "medium", "high", "xhigh", "max", "ultra"])
                    selections = [assignment_for(plan, node) for node in (
                        "tech_lead", "senior_engineer", "impact_mapper")]
                    selections += [plan[key] for key in ("supervisor_recommendation",
                                   "publication_assignment", "simplification_assignment")]
                    for selection in selections:
                        self.assertEqual({key: selection[key] for key in pair}, pair)
                        self.assertEqual(selection["dispatch_model"], "gpt-6.1-terra")
                        self.assertNotIn("dispatch_runtime", selection)
                    self.assertEqual(plan, reconstruct_execution_plan("RUN-1", task, plan))
                    self.assertIsNone(dispatch_weight_for("gpt-6.1-terra", effort))
                    self.assertNotIn(("gpt-6.1-terra", effort), supported_dispatch_weights())
                    for revision in SUPPORTED_CATALOG_REVISIONS[host]:
                        if revision >= 10:
                            continue
                        with self.assertRaisesRegex(ValueError, "MODEL_ASSIGNMENT_INVALID"):
                            selected_dispatch_model(host, "gpt-6.1-terra", effort, revision)
                    with self.assertRaisesRegex(ValueError, "MODEL_ASSIGNMENT_INVALID"):
                        reconstruct_execution_plan("RUN-1", task, {
                            "host": host, "catalog_revision": 9, "simplification_review_version": 1,
                        })

    def test_terra_rejects_invalid_efforts_names_and_hosts(self):
        for host in ("codex", "codex-astra"):
            for effort in ("none", "minimal", "inherited", "HIGH", "unknown"):
                task = self.task_v2()
                task["model_overrides"] = {"tech_lead": {
                    "model": "gpt-6.1-terra", "reasoning_effort": effort,
                }}
                error = "MODEL_OVERRIDES_INVALID" if effort == "inherited" else "MODEL_ASSIGNMENT_INVALID"
                with self.subTest(host=host, effort=effort), self.assertRaisesRegex(ValueError, error):
                    build_execution_plan("RUN-1", task, host=host)
            for model in ("gpt-6.1-terra-high", "gpt-6.1-Terra", "gpt-6.1-tera"):
                with self.subTest(host=host, model=model), self.assertRaisesRegex(ValueError, "MODEL_ASSIGNMENT_INVALID"):
                    selected_dispatch_model(host, model, "high")
        for host in ("claude", "cursor", "unsupported"):
            error = "HOST_UNSUPPORTED" if host == "unsupported" else "MODEL_ASSIGNMENT_INVALID"
            with self.subTest(host=host), self.assertRaisesRegex(ValueError, error):
                selected_dispatch_model(host, "gpt-6.1-terra", "high")

    def test_revision_nine_baseline_digests_and_muse_routes_remain_exact(self):
        # Captured from unchanged base 8cf26c72 with the existing TaskCase fixtures.
        digests = {
            "codex": ("01861410ea766747abe4ed3f6482ba236280ab39b4ce298c1c4d2dc250394134",
                      "c9be2561436c234e219f117b0d4ec4857520dbcf456ccc8d38b3fdad11074f5a",
                      "c394fb86108039004fe3ac68cbd4fa077dc3d9a47cb4d054814a3edf7227f336"),
            "codex-astra": ("ccd4742a29a7d0bc8c96da28d33efb0205335347ec3b5483412222b65c62571d",
                            "4190f3ce6a69cdfaaed7a2ecd5bc3da6af343054d366144cabb285e8637ec8ab",
                            "7b2752700b4d398604a8610bef10b0e37bd390e2f6f01b9c37afa676ce4813a4"),
        }
        for host, expected in digests.items():
            for fixture, digest in zip(("task", "task_v2", "muse"), expected):
                with self.subTest(host=host, fixture=fixture):
                    task = self.task() if fixture == "task" else self.task_v2()
                    if fixture == "muse":
                        task["model_overrides"] = {key: {"model": MUSE_MODEL, "reasoning_effort": "low"}
                            for key in ("tech_lead", "publication_assignment", "simplification_assignment")}
                    old = reconstruct_execution_plan("RUN-1", task, {
                        "host": host, "catalog_revision": 9, "code_review_panel_version": 1,
                        "simplification_review_version": 1, "capability_projection_version": 1,
                    })
                    self.assertEqual(old["plan_digest"], digest)
                    self.assertNotIn("gpt-6.1-terra", old["model_options"])
                    self.assertEqual(old, reconstruct_execution_plan("RUN-1", task, old))
                    current = reconstruct_execution_plan("RUN-1", task, {
                        **old, "catalog_revision": 10,
                    })
                    for key in old.keys() - {"catalog_revision", "model_options", "plan_digest"}:
                        self.assertEqual(old[key], current[key], key)
                    if fixture == "muse":
                        for plan in (old, current):
                            for selection in (assignment_for(plan, "tech_lead"), plan["publication_assignment"],
                                              plan["simplification_assignment"]):
                                self.assertEqual(selection["dispatch_runtime"], "opencode-cli")

    def test_projection_version_is_approval_bound_and_unknown_versions_fail_closed(self):
        task = self.task()
        plan = build_execution_plan("RUN-1", task)
        self.assertEqual(1, plan["capability_projection_version"])
        self.assertEqual(plan, reconstruct_execution_plan("RUN-1", task, plan))
        for version in (None, 0, 2, True, "1"):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "CAPABILITY_PROJECTION_VERSION_INVALID"):
                reconstruct_execution_plan("RUN-1", task, {**plan, "capability_projection_version": version})

    def test_role_projection_retains_exact_approved_files_under_directory_ceilings(self):
        policy = json.loads(self.policy_bytes)
        grants = [{"effect": "filesystem_write", "action": "edit", "target_ref": target}
                  for target in ("repo:src/slots.py", "repo:src/test_slots.py")]
        task = self.task()
        task["authority"]["capabilities"] += grants
        engineer = effective_role_capabilities(policy, task, "senior_engineer")
        self.assertEqual(grants, [item for item in engineer if item["effect"] == "filesystem_write"])
        self.assertFalse(any(item["target_ref"] == "repo:src/" for item in engineer))
        for role in ("code_reviewer", "security_reviewer", "tech_lead"):
            self.assertFalse(any(item["effect"] == "filesystem_write"
                                 for item in effective_role_capabilities(policy, task, role)))

    def test_simplification_assignment_is_bound_separately_from_delivery_panel(self):
        for host in known_hosts():
            for task in (self.task(), self.task_v2(route="fast_path"), self.task_delivery_only()):
                with self.subTest(host=host, route=task["minimum_route"]):
                    plan = build_execution_plan("RUN-1", task, host=host)
                    review = plan["simplification_assignment"]
                    panel = assignment_for(plan, "code_reviewer")
                    self.assertEqual(plan["simplification_review_version"], 1)
                    self.assertEqual(review["role"], "code_reviewer")
                    self.assertEqual(review["code_review_assignment"], {
                        "focus": "simplification", "required_skill": None,
                    })
                    self.assertEqual((review["model"], review["reasoning_effort"]),
                                     (panel["model"], panel["reasoning_effort"]))
                    self.assertEqual(review["max_passes_per_generation"], 1)
                    self.assertEqual(len([row for row in plan["assignments"]
                                          if row.get("code_review_assignment") and row["node_key"] != "advisory_reviewer"]), 4)
                    self.assertEqual(reconstruct_execution_plan("RUN-1", task, plan), plan)

    def test_simplification_override_changes_digest_and_preserves_runtime(self):
        task = self.task_v2()
        before = build_execution_plan("RUN-1", task)
        for model, effort in (("gpt-6.1-sol", "medium"), (MUSE_MODEL, "low")):
            with self.subTest(model=model):
                task["model_overrides"] = {"simplification_assignment": {
                    "model": model, "reasoning_effort": effort,
                }}
                plan = build_execution_plan("RUN-1", task)
                review = plan["simplification_assignment"]
                self.assertEqual((review["model"], review["reasoning_effort"]), (model, effort))
                self.assertNotEqual(plan["plan_digest"], before["plan_digest"])
                self.assertEqual(reconstruct_execution_plan("RUN-1", task, plan), plan)
                if model == MUSE_MODEL:
                    self.assertEqual(review["dispatch_runtime"], "opencode-cli")
        task["model_overrides"]["simplification_assignment"]["reasoning_effort"] = "max"
        with self.assertRaisesRegex(ValueError, "MODEL_ASSIGNMENT_INVALID"):
            build_execution_plan("RUN-1", task)

    def test_simplification_does_not_upgrade_historical_or_nondelivery_plans(self):
        task = self.task_v2()
        old = reconstruct_execution_plan("RUN-1", task, {
            "host": DEFAULT_HOST, "catalog_revision": CURRENT_CATALOG_REVISIONS[DEFAULT_HOST],
            "code_review_panel_version": 1,
        })
        self.assertNotIn("simplification_assignment", old)
        self.assertNotIn("simplification_review_version", old)
        self.assertEqual(reconstruct_execution_plan("RUN-1", task, old), old)
        for mode, route in (("advisory", "advisory"), ("design", "design_only")):
            task = self.task_v2(mode=mode, route=route)
            plan = build_execution_plan("RUN-1", task)
            self.assertNotIn("simplification_assignment", plan)
            self.assertEqual(reconstruct_execution_plan("RUN-1", task, plan), plan)
            task["model_overrides"] = {"simplification_assignment": {
                "model": "gpt-6.1-sol", "reasoning_effort": "low",
            }}
            with self.assertRaisesRegex(ValueError, "SIMPLIFICATION_REVIEW_NOT_ENABLED"):
                build_execution_plan("RUN-1", task)

    def test_invalid_simplification_version_fails_closed(self):
        for marker in (None, True, 0, 2, "1", []):
            with self.subTest(marker=marker), self.assertRaisesRegex(ValueError, "SIMPLIFICATION_REVIEW_VERSION_INVALID"):
                reconstruct_execution_plan("RUN-1", self.task_v2(), {"simplification_review_version": marker})
        with self.assertRaisesRegex(ValueError, "SIMPLIFICATION_REVIEW_VERSION_INVALID"):
            reconstruct_execution_plan("RUN-1", self.task_v2(mode="advisory", route="advisory"), {
                "simplification_review_version": 1,
            })

    def test_bug_hunter_binds_host_skill_and_review_model(self):
        for host, required_skill in (("codex", "review-agent"), ("codex-astra", "review-agent"),
                                     ("cursor", "review-bugbot"), ("claude", "bug-hunter-review")):
            with self.subTest(host=host):
                plan = build_execution_plan("RUN-1", self.task_v2(), host=host)
                hunter = assignment_for(plan, "code_reviewer_bug_hunter")
                self.assertEqual(hunter["role"], "code_reviewer")
                self.assertEqual(hunter["code_review_assignment"], {"focus": "bug_hunting", "required_skill": required_skill})
                self.assertEqual((hunter["model"], hunter["reasoning_effort"]),
                                 (assignment_for(plan, "code_reviewer")["model"],
                                  "xhigh" if host == "codex" else "high"))
                self.assertEqual(reconstruct_execution_plan("RUN-1", self.task_v2(), plan), plan)

    def test_invalid_panel_version_fails_closed(self):
        for marker in (None, True, 0, 2, "1", []):
            with self.subTest(marker=marker), self.assertRaisesRegex(ValueError, "CODE_REVIEW_PANEL_VERSION_INVALID"):
                reconstruct_execution_plan("RUN-1", self.task(), {"code_review_panel_version": marker})

    def test_retired_models_cannot_enter_new_plans_or_legacy_selection_fallback(self):
        for host in known_hosts():
            for model in ("gpt-5.6-sol", "gpt-5.6-luna", "gpt-5.6-terra"):
                for revision in (None, CURRENT_CATALOG_REVISIONS[host]):
                    with self.subTest(host=host, model=model, revision=revision):
                        with self.assertRaisesRegex(ValueError, "MODEL_RETIRED"):
                            selected_dispatch_model(host, model, "max", revision)
                for key in ("tech_lead", "impact_mapper", "design_research_validation",
                            "supervisor_recommendation", "publication_assignment", "simplification_assignment"):
                    task = self.task_v2()
                    task["model_overrides"] = {key: {"model": model, "reasoning_effort": "max"}}
                    with self.subTest(host=host, model=model, key=key):
                        with self.assertRaisesRegex(ValueError, "MODEL_RETIRED"):
                            build_execution_plan("RUN-1", task, host=host)

    def test_revision_seven_and_cursor_three_keep_recorded_digests(self):
        for host, revision, digest in (
            ("codex", 7, "72366eef1929dba0e3b467888c0d3d3a716e82725909ea46ab94afd02f745732"),
            ("codex-astra", 7, "7af80b3eb9bcf15fa5f8da734629f2e10210790272027657aafd9fbb986733f8"),
            ("cursor", 3, "6192d520850fc5d31af8ef58d7712ffc6417a213cfffb56c6da5b486313361c5"),
        ):
            with self.subTest(host=host):
                plan = reconstruct_execution_plan(
                    "RUN-1", self.task_v2(), {"host": host, "catalog_revision": revision},
                )
                self.assertEqual(plan["plan_digest"], digest)
                self.assertIn("gpt-5.6-sol", plan["model_options"])
                self.assertEqual(reconstruct_execution_plan("RUN-1", self.task_v2(), plan), plan)
                self.assertNotEqual(build_execution_plan("RUN-1", self.task_v2(), host=host)["plan_digest"], digest)

    def test_historical_retired_override_is_a_record_not_a_new_selection(self):
        for host, revision in (("codex", 7), ("codex-astra", 7), ("cursor", 3)):
            task = self.task_v2()
            task["model_overrides"] = {
                "tech_lead": {"model": "gpt-5.6-sol", "reasoning_effort": "medium"},
            }
            plan = reconstruct_execution_plan("RUN-1", task, {"host": host, "catalog_revision": revision})
            self.assertEqual(assignment_for(plan, "tech_lead")["model"], "gpt-5.6-sol")
            self.assertEqual(reconstruct_execution_plan("RUN-1", task, plan), plan)
            with self.assertRaisesRegex(ValueError, "MODEL_RETIRED"):
                build_execution_plan("RUN-1", task, host=host)

    def test_current_recommendations_and_available_alternatives(self):
        expected = {
            "codex-astra": ("gpt-6.3-astra", "gpt-6.2-sol"),
            "codex": ("gpt-6.2-sol", "gpt-6.2-sol"),
            "claude": ("claude-opus-5-5", "claude-sonnet-5-5"),
            "cursor": ("grok-4.7", "gemini-3.8-flash"),
        }
        for host, (core, scout) in expected.items():
            plan = build_execution_plan("RUN-1", self.task_v2(), host=host)
            self.assertEqual(plan["catalog_revision"], CURRENT_CATALOG_REVISIONS[host])
            for node in ("tech_lead", "senior_engineer", "test_engineer"):
                row = assignment_for(plan, node)
                expected_pair = (MUSE_MODEL, "xhigh") if host == "codex" and node == "test_engineer" else (
                    core, "xhigh" if host == "codex" else "medium")
                self.assertEqual((row["model"], row["reasoning_effort"]), expected_pair)
            helper_effort = "low"
            self.assertEqual(plan["helper_recommendation"], {"model": scout, "reasoning_effort": helper_effort})
            for node in ("impact_mapper", "design_research_architecture", "design_research_validation"):
                row = assignment_for(plan, node)
                expected_pair = (MUSE_MODEL, "xhigh") if host == "codex" else (scout, helper_effort)
                self.assertEqual((row["model"], row["reasoning_effort"]), expected_pair)
            self.assertEqual(plan["publication_assignment"]["reasoning_effort"], helper_effort)
            if host in {"codex", "codex-astra"}:
                self.assertEqual(plan["economy_fanout_option"], {
                    "model": "gpt-6.2-sol", "reasoning_effort": "low",
                })
                self.assertEqual(plan["external_economy_option"], {
                    "model": MUSE_MODEL, "reasoning_effort": "xhigh", "dispatch_runtime": "opencode-cli",
                })
                self.assertEqual(plan["model_options"][MUSE_MODEL],
                                 ["minimal", "low", "medium", "high", "xhigh"])
            else:
                self.assertNotIn("economy_fanout_option", plan)
                self.assertNotIn("external_economy_option", plan)
                self.assertNotIn(MUSE_MODEL, plan["model_options"])
            self.assertIn(core, plan["model_options"])
            self.assertEqual(reconstruct_execution_plan("RUN-1", self.task_v2(), plan), plan)
        for host in known_hosts():
            plan = build_execution_plan("RUN-1", self.task_v2(), host=host)
            self.assertFalse(any(model.startswith("gpt-5.6-") for model in plan["model_options"]))
            self.assertFalse(any(row["model"].startswith("gpt-5.6-") for row in plan["assignments"]))
        self.assertIn("gpt-6-sol", build_execution_plan("RUN-1", self.task_v2())["model_options"])
        self.assertIn("gpt-6.1-sol", build_execution_plan("RUN-1", self.task_v2())["model_options"])
        self.assertIn("gpt-6.2-sol", build_execution_plan("RUN-1", self.task_v2())["model_options"])

    def test_muse_rejects_unavailable_effort_host_and_supervisor(self):
        for host, node, effort, error in (
            ("codex", "impact_mapper", "max", "MODEL_ASSIGNMENT_INVALID"),
            ("claude", "impact_mapper", "low", "MODEL_ASSIGNMENT_INVALID"),
            ("cursor", "impact_mapper", "low", "MODEL_ASSIGNMENT_INVALID"),
            ("codex-astra", "supervisor_recommendation", "low", "SUPERVISOR_MODEL_RUNTIME_UNSUPPORTED"),
        ):
            task = self.task_v2()
            task["model_overrides"] = {node: {"model": MUSE_MODEL, "reasoning_effort": effort}}
            with self.subTest(host=host, node=node), self.assertRaisesRegex(ValueError, error):
                build_execution_plan("RUN-1", task, host=host)

    def test_codex_revision_six_retains_approved_plan_digests(self):
        expected_digests = {
            "codex": "76dda252f4a359ebf2b1b826f2c8cd74055115bec6c9dcdf06926e1db5f98193",
            "codex-astra": "6f45a16d1e1e08f9f45941396d994367f4f7e4e54f882479e02b6bc5720807af",
        }
        for host, digest in expected_digests.items():
            plan = reconstruct_execution_plan(
                "RUN-1", self.task_v2(), {"host": host, "catalog_revision": 6},
            )
            self.assertEqual(plan["plan_digest"], digest)
            self.assertNotIn("gpt-6.1-sol", plan["model_options"])
            self.assertEqual(reconstruct_execution_plan("RUN-1", self.task_v2(), plan), plan)

    def test_sol_six_one_selections_reconstruct_and_reject_unsupported_efforts(self):
        for host in ("codex", "codex-astra"):
            for effort in ("low", "medium", "high", "xhigh", "max"):
                with self.subTest(host=host, effort=effort):
                    task = self.task_v2()
                    task["model_overrides"] = {
                        "tech_lead": {"model": "gpt-6.1-sol", "reasoning_effort": effort},
                    }
                    plan = build_execution_plan("RUN-1", task, host=host)
                    selected = assignment_for(plan, "tech_lead")
                    self.assertEqual((selected["model"], selected["reasoning_effort"], selected["dispatch_model"]),
                                     ("gpt-6.1-sol", effort, "gpt-6.1-sol"))
                    self.assertEqual(reconstruct_execution_plan("RUN-1", task, plan), plan)
                    for revision in (3, 4, 5, 6):
                        with self.assertRaisesRegex(ValueError, "MODEL_ASSIGNMENT_INVALID"):
                            reconstruct_execution_plan("RUN-1", task, {"host": host, "catalog_revision": revision})
            for effort in ("none", "minimal", "ultra", "inherited"):
                task = self.task_v2()
                task["model_overrides"] = {
                    "tech_lead": {"model": "gpt-6.1-sol", "reasoning_effort": effort},
                }
                error = "MODEL_OVERRIDES_INVALID" if effort == "inherited" else "MODEL_ASSIGNMENT_INVALID"
                with self.subTest(host=host, effort=effort), self.assertRaisesRegex(ValueError, error):
                    build_execution_plan("RUN-1", task, host=host)

    def test_codex_revision_three_reconstructs_original_recommendations_and_options(self):
        for host, core in (("codex", "gpt-5.6-sol"), ("codex-astra", "gpt-6-astra")):
            plan = reconstruct_execution_plan(
                "RUN-1", self.task_v2(), {"host": host, "catalog_revision": 3},
            )
            self.assertEqual(assignment_for(plan, "tech_lead")["model"], core)
            self.assertEqual(assignment_for(plan, "impact_mapper")["model"], "gpt-5.6-luna")
            self.assertEqual(plan["helper_recommendation"]["model"], "gpt-5.6-luna")
            self.assertNotIn("gpt-6-sol", plan["model_options"])
            self.assertNotIn("gpt-6-luna", plan["model_options"])
            self.assertEqual(reconstruct_execution_plan("RUN-1", self.task_v2(), plan), plan)

    def test_codex_revision_four_retains_approved_plan_digests(self):
        expected_digests = {
            "codex-astra": "4c7d29c083d2019ebda9f0c404f8053812b3198efe86169b866d5ecc53bffa89",
            "codex": "550860b5764d72e9d59d53bcec408e5db8ab6391859d3dc55c7fb71a2d1d32db",
        }
        for host, digest in expected_digests.items():
            plan = reconstruct_execution_plan(
                "RUN-1", self.task_v2(), {"host": host, "catalog_revision": 4},
            )
            self.assertEqual(plan["plan_digest"], digest)
            self.assertEqual(plan["helper_recommendation"]["reasoning_effort"], "low")
            self.assertEqual(assignment_for(plan, "impact_mapper")["reasoning_effort"], "low")

    def test_codex_revision_five_retains_approved_plan_digests(self):
        expected_digests = {
            "codex-astra": "6d71352cd2cdf4119b8e55881a7075f9b6770c1f3592980bd6447773902ee9ac",
            "codex": "bfffd45c8cb2d3b759aaa247feb1f20fdaa1b65881065d6a66858f8ac13c477a",
        }
        for host, digest in expected_digests.items():
            plan = reconstruct_execution_plan(
                "RUN-1", self.task_v2(), {"host": host, "catalog_revision": 5},
            )
            self.assertEqual(plan["plan_digest"], digest)
            self.assertEqual(plan["helper_recommendation"], {
                "model": "gpt-6-luna", "reasoning_effort": "max",
            })
            self.assertNotIn("economy_fanout_option", plan)

    def test_codex_economy_fanout_selection_is_exact_and_reconstructs(self):
        for host in ("codex-astra", "codex"):
            task = self.task_v2()
            pair = {"model": "gpt-6.1-sol", "reasoning_effort": "low"}
            task["model_overrides"] = {
                key: pair for key in (
                    "impact_mapper", "design_research_architecture", "design_research_validation",
                    "publication_assignment",
                )
            }
            plan = build_execution_plan("RUN-1", task, host=host)
            self.assertEqual(plan["economy_fanout_option"], {"model": "gpt-6.2-sol", "reasoning_effort": "low"})
            for key in ("impact_mapper", "design_research_architecture", "design_research_validation"):
                assignment = assignment_for(plan, key)
                self.assertEqual((assignment["model"], assignment["reasoning_effort"]),
                                 ("gpt-6.1-sol", "low"))
            self.assertEqual(plan["publication_assignment"]["model"], "gpt-6.1-sol")
            self.assertEqual(reconstruct_execution_plan("RUN-1", task, plan), plan)

    def test_alternative_models_are_not_rejected_as_nondefault(self):
        for host, model, effort in (("cursor", "gemini-3.8-flash", "medium"),
                                    ("claude", "claude-sonnet-5", "high"),
                                    ("codex-astra", "gpt-6-sol", "medium")):
            task = self.task_v2()
            task["model_overrides"] = {"tech_lead": {"model": model, "reasoning_effort": effort}}
            plan = build_execution_plan("RUN-1", task, host=host)
            selected = assignment_for(plan, "tech_lead")
            self.assertEqual((selected["model"], selected["reasoning_effort"]), (model, effort))
            self.assertEqual(reconstruct_execution_plan("RUN-1", task, plan), plan)

    def test_selected_plan_cannot_be_reinterpreted_as_historical(self):
        task = self.task_v2()
        task["model_overrides"] = {"tech_lead": {"model": "gpt-5.6-sol", "reasoning_effort": "medium"}}
        for revision in (None, 2):
            stored = {"host": "codex-astra"}
            if revision is not None:
                stored["catalog_revision"] = revision
            with self.assertRaisesRegex(ValueError, "MODEL_OVERRIDES_REQUIRE_CATALOG_3"):
                reconstruct_execution_plan("RUN-1", task, stored)

    def test_v1_plan_shape_and_digest_remain_frozen(self):
        plan = reconstruct_execution_plan("RUN-1", self.task(), {"host": "codex"})
        self.assertEqual(
            set(plan), {
                "approval_id", "approval_required", "assignments", "host",
                "mandatory_impact_tags", "minimum_route", "plan_digest",
                "publication_assignment", "run_id", "schema_version", "size",
                "size_recommendation", "size_recommendation_reason", "size_source",
                "supervisor_recommendation", "task_id",
            },
        )
        self.assertEqual(
            plan["plan_digest"],
            "4f1be289d36f4b025ab1a4e56d56cd1be6152246942e9a13370dd30f8be865f0",
        )
        self.assertEqual(
            build_execution_plan("RUN-1", self.task(), "small")["size"], "small",
        )

    def test_v2_full_delivery_uses_structured_size_policy(self):
        cases = (
            ({}, "small", ["bounded_low_risk_low_uncertainty"]),
            ({"risk": "medium"}, "medium", ["risk_medium"]),
            ({"scope_extent": "cross_file"}, "medium", ["scope_cross_file"]),
            ({"uncertainty": "medium"}, "medium", ["uncertainty_medium"]),
            ({"tags": ["release_operations"]}, "medium", ["mandatory_nonsecurity_impact_tag"]),
            ({"risk": "high"}, "large", ["risk_high_or_critical"]),
            ({"risk": "critical", "tags": ["security_privacy"]}, "large", ["risk_high_or_critical", "security_privacy_required"]),
            ({"tags": ["security_privacy"]}, "large", ["security_privacy_required"]),
            ({"uncertainty": "high"}, "large", ["uncertainty_high"]),
            ({"scope_extent": "broadly_cross_cutting"}, "large", ["scope_broadly_cross_cutting"]),
        )
        for arguments, expected_size, reasons in cases:
            with self.subTest(arguments=arguments):
                plan = build_execution_plan("RUN-1", self.task_v2(**arguments))
                self.assertEqual(plan["size"], expected_size)
                self.assertEqual(plan["size_policy_version"], 2)
                self.assertEqual(plan["size_recommendation_reason_codes"], reasons)
                self.assertEqual(
                    set(plan["size_recommendation_inputs"]),
                    {"risk_level", "mandatory_impact_tags", "model_sizing"},
                )
                self.assertEqual(plan["minimum_route"], "full_delivery")

    def test_v2_override_cannot_drop_below_safety_floor(self):
        with self.assertRaisesRegex(ValueError, "EXECUTION_SIZE_BELOW_SAFETY_FLOOR"):
            build_execution_plan("RUN-1", self.task_v2(risk="high"), "medium")
        with self.assertRaisesRegex(ValueError, "EXECUTION_SIZE_BELOW_SAFETY_FLOOR"):
            build_execution_plan("RUN-1", self.task_v2(scope_extent="cross_file"), "small")
        self.assertEqual(
            build_execution_plan("RUN-1", self.task_v2(), "large")["size"], "large",
        )

    def test_host_and_supervisor_mappings_are_unchanged_for_v2(self):
        codex = reconstruct_execution_plan("RUN-1", self.task_v2(), {"host": "codex", "catalog_revision": 2})
        cursor = reconstruct_execution_plan("RUN-1", self.task_v2(), {"host": "cursor", "catalog_revision": 2})
        self.assertEqual(
            (codex["supervisor_recommendation"]["model"], codex["supervisor_recommendation"]["reasoning_effort"]),
            ("gpt-5.6-sol", "xhigh"),
        )
        self.assertEqual(
            (cursor["supervisor_recommendation"]["model"], cursor["supervisor_recommendation"]["reasoning_effort"]),
            ("cursor-grok-4.6", "high"),
        )
        cursor_assignments = {
            item["node_key"]: (item["model"], item["reasoning_effort"])
            for item in cursor["assignments"]
        }
        self.assertEqual(cursor_assignments["senior_engineer"], ("cursor-grok-4.6", "medium"))
        self.assertEqual(cursor_assignments["tech_lead"], ("cursor-grok-4.6", "medium"))

    def test_size_assignment_matrix_is_exact(self):
        self.assertEqual(SIZE_ASSIGNMENTS, EXPECTED_SIZE_ASSIGNMENTS)

    def test_impact_mapper_always_uses_economy_class(self):
        assignments = {
            size: roles["impact_mapper"] for size, roles in CLASS_ASSIGNMENTS.items()
        }
        self.assertEqual(
            assignments,
            {
                "small": ("economy", "max"),
                "medium": ("economy", "max"),
                "large": ("economy", "max"),
            },
        )

    def test_luna_and_design_model_invariants_hold_at_every_size(self):
        for size, assignments in SIZE_ASSIGNMENTS.items():
            for role, (model, effort) in assignments.items():
                if model == "gpt-5.6-luna":
                    self.assertEqual(effort, "max", (size, role))
            self.assertEqual(assignments["tech_lead"][0], "gpt-5.6-sol")
            self.assertEqual(assignments["architect"][0], "gpt-5.6-sol")

    def test_sol_and_muse_are_the_default_for_every_size(self):
        muse_nodes = {"impact_mapper", "design_research_architecture", "design_research_validation",
                      "code_reviewer_naming", "test_engineer"}
        for size in ("small", "medium", "large"):
            plan = build_execution_plan("RUN-1", self.task(), size)
            self.assertEqual(plan, build_execution_plan("RUN-1", self.task(), size, host="codex"))
            self.assertEqual(plan["host"], "codex")
            self.assertEqual(plan["catalog_revision"], 13)
            for row in plan["assignments"]:
                if row["role"] == "supervisor":
                    self.assertEqual((row["model"], row["reasoning_effort"]), ("primary-thread", "inherited"))
                    continue
                expected = MUSE_MODEL if row["node_key"] in muse_nodes else "gpt-6.2-sol"
                self.assertEqual((row["model"], row["reasoning_effort"], row["dispatch_model"]),
                                 (expected, "xhigh", expected), row["node_key"])
                if expected == MUSE_MODEL:
                    self.assertEqual(row["dispatch_runtime"], "opencode-cli")
                else:
                    self.assertNotIn("dispatch_runtime", row)
            self.assertEqual(plan["supervisor_recommendation"], {
                "model": "gpt-6.2-sol", "reasoning_effort": "xhigh", "dispatch_model": "gpt-6.2-sol",
            })
            self.assertEqual(plan["simplification_assignment"]["reasoning_effort"], "xhigh")
            self.assertEqual(plan["publication_assignment"]["reasoning_effort"], "low")
            self.assertEqual(plan["helper_recommendation"], {"model": "gpt-6.2-sol", "reasoning_effort": "low"})
            self.assertEqual(plan, reconstruct_execution_plan("RUN-1", self.task(), plan, size))

    def test_new_plans_follow_the_host_but_replay_uses_the_approved_catalog(self):
        task = self.task_v2()
        options = {"gpt-7.2-sol": ("low", "xhigh"), "gpt-7.10-sol": ("xhigh",),
                   "gpt-8-astra": ("high", "medium"), "gpt-7.1-sol": ("xhigh",)}
        with patch("graph_engine.hosts.native_catalog", return_value=options):
            plan = build_execution_plan("RUN-1", task)
            astra = build_execution_plan("RUN-1", task, host="codex-astra")
            self.assertEqual("gpt-7.10-sol", assignment_for(plan, "tech_lead")["model"])
            self.assertEqual("gpt-7.2-sol", plan["helper_recommendation"]["model"])
            self.assertEqual("gpt-8-astra", assignment_for(astra, "tech_lead")["model"])
        with patch("graph_engine.hosts.native_catalog", side_effect=AssertionError("cache lookup")):
            for saved in (plan, astra):
                self.assertEqual(saved, reconstruct_execution_plan("RUN-1", task, saved))
            old = reconstruct_execution_plan("RUN-1", task, {"host": "codex", "catalog_revision": 12})
            self.assertEqual("gpt-6.1-sol", old["supervisor_recommendation"]["model"])

    def test_no_optional_sol_suggestion_when_only_explicit_assignments_are_available(self):
        task = self.task_v2()
        task["model_overrides"] = {
            key: {"model": "gpt-8-astra", "reasoning_effort": "medium"}
            for key in ("impact_mapper", "design_research_architecture", "design_research_validation",
                        "code_reviewer_naming", "publication_assignment")
        }
        with patch("graph_engine.hosts.native_catalog", return_value={"gpt-8-astra": ("medium", "high")}):
            plan = build_execution_plan("RUN-1", task, host="codex-astra")
        self.assertNotIn("helper_recommendation", plan)
        self.assertNotIn("economy_fanout_option", plan)
        self.assertEqual(plan, reconstruct_execution_plan("RUN-1", task, plan))

    def test_current_codex_catalog_selects_native_62_exactly(self):
        for model in ("gpt-6.2-sol", "gpt-6.2-astra"):
            for effort in ("low", "medium", "high", "xhigh", "max", "ultra"):
                with self.subTest(model=model, effort=effort):
                    task = self.task_v2()
                    task["model_overrides"] = {"tech_lead": {"model": model, "reasoning_effort": effort}}
                    plan = build_execution_plan("RUN-1", task)
                    assignment = assignment_for(plan, "tech_lead")
                    self.assertEqual(
                        (assignment["model"], assignment["reasoning_effort"], assignment["dispatch_model"]),
                        (model, effort, model),
                    )
                    self.assertNotIn("dispatch_runtime", assignment)
                    self.assertEqual(plan, reconstruct_execution_plan("RUN-1", task, plan))
                    with self.assertRaisesRegex(ValueError, "MODEL_ASSIGNMENT_INVALID"):
                        reconstruct_execution_plan("RUN-1", task, {"host": "codex", "catalog_revision": 11})

    def test_documented_family_routing_binds_pairs_by_role_difficulty(self):
        catalog = Path(__file__).resolve().parents[1] / "references" / "model-catalogs.md"
        section = catalog.read_text(encoding="utf-8").split("## Native family routing preset\n", 1)[1]
        section = section.split("\n## ", 1)[0]
        documented_pairs = {}
        for line in section.splitlines():
            columns = line.strip().strip("|").split("|")
            if len(columns) != 4 or not columns[0].lstrip().startswith("`"):
                continue
            keys, routine, demanding = (column.replace("`", "") for column in columns[:3])
            routine_pair = tuple(part.strip() for part in routine.split("/"))
            demanding_pair = tuple(part.strip() for part in demanding.split("/"))
            for key in map(str.strip, keys.split(",")):
                self.assertNotIn(key, documented_pairs)
                documented_pairs[key] = routine_pair, demanding_pair

        default_delivery = build_execution_plan("RUN-1", self.task_v2())
        operational_keys = {
            row["node_key"] for row in default_delivery["assignments"]
            if row["role"] != "supervisor" and row["dispatch_when"] != "legacy research workflow only"
        }
        operational_keys.update({
            "supervisor_recommendation", "simplification_assignment", "publication_assignment",
        })
        self.assertEqual(set(documented_pairs), operational_keys)

        sol, astra = "Sol", "Astra"
        specialists = {
            "security_reviewer", "release_operations_reviewer",
            "audio_realtime_specialist", "ios_platform_specialist",
        }
        expected_pairs = {
            **dict.fromkeys((
                "impact_mapper", "supervisor_recommendation", "senior_engineer", "code_reviewer",
                "code_reviewer_architecture", "code_reviewer_bug_hunter", "test_engineer", *specialists,
            ), ((sol, "high"), (sol, "xhigh"))),
            **dict.fromkeys(("tech_lead", "architect"), ((sol, "high"), (astra, "xhigh"))),
            **dict.fromkeys(("code_reviewer_naming", "simplification_assignment"),
                            ((sol, "medium"), (sol, "high"))),
            "advisory_reviewer": ((sol, "medium"), (astra, "xhigh")),
            "publication_assignment": ((sol, "low"), (sol, "low")),
        }
        self.assertEqual(documented_pairs, expected_pairs)

        planning_roles = {"impact_mapper", "supervisor_recommendation"}
        delivery_roles = set(expected_pairs) - {"advisory_reviewer"}
        design_roles = planning_roles | {"tech_lead", "architect"} | specialists
        demanding_delivery_roles = design_roles | {
            "senior_engineer", "code_reviewer_bug_hunter", "test_engineer",
        }
        cases = (
            (self.task_v2(), "small", delivery_roles, set()),
            (self.task_v2(risk="high", uncertainty="high"), "large", delivery_roles, demanding_delivery_roles),
            (self.task_v2(mode="advisory", route="advisory"), "small",
             planning_roles | {"advisory_reviewer"}, set()),
            (self.task_v2(mode="design_only", route="design_only", uncertainty="high"), "large",
             design_roles, design_roles),
        )
        for task, size, roles, demanding_roles in cases:
            with self.subTest(mode=task["request_mode"], size=size):
                task["model_overrides"] = {}
                for key in sorted(roles):
                    routine, demanding = documented_pairs[key]
                    model, effort = demanding if key in demanding_roles else routine
                    model = {"Sol": "gpt-6.2-sol", "Astra": "gpt-6.3-astra"}[model]
                    task["model_overrides"][key] = {"model": model, "reasoning_effort": effort}
                plan = build_execution_plan("RUN-1", task)
                self.assertEqual(plan["size"], size)
                self.assertEqual("simplification_assignment" in plan, task["request_mode"] == "delivery")
                self.assertEqual(plan, reconstruct_execution_plan("RUN-1", task, plan))
                rows = {row["node_key"]: row for row in plan["assignments"]}
                for key, pair in task["model_overrides"].items():
                    row = rows[key] if key in rows else plan[key]
                    self.assertEqual({field: row[field] for field in pair}, pair, key)
                    self.assertEqual(row["dispatch_model"], pair["model"], key)
                    self.assertNotIn("dispatch_runtime", row, key)

    def test_design_workflow_marker_is_digest_bound_and_strict(self):
        task = self.task_v2()
        plan = build_execution_plan("RUN-1", task)
        self.assertEqual(plan["design_workflow_version"], 1)
        for marker in (None, True, 1.0, "1", 0, 2):
            with self.subTest(marker=marker):
                with self.assertRaisesRegex(ValueError, "DESIGN_WORKFLOW_VERSION_INVALID"):
                    reconstruct_execution_plan("RUN-1", task, {**plan, "design_workflow_version": marker})
        legacy = dict(plan)
        del legacy["design_workflow_version"]
        rebuilt = reconstruct_execution_plan("RUN-1", task, legacy)
        self.assertNotIn("design_workflow_version", rebuilt)
        self.assertNotEqual(plan["plan_digest"], rebuilt["plan_digest"])

    def test_revision_ten_digests_and_muse_routes_remain_exact(self):
        digests = {
            "codex": ("c063367b4e25d447e9765ab38d2f7617958a699e0ac294477ad98e94f080e850",
                      "4b412e8e2fca633552981a4bc611197622bc46013a068e45a7ece579f2fb5b7c",
                      "d5db33f276b7526accecb3a2b017f96f7b8130ff2f37dda6d96c259f06d2c6b2"),
            "codex-astra": ("f452eb6cb83fb1c212c04266475da557f0f9411984ef32475db5f8bf9cb732f0",
                            "781923412237c46bd3984be3cc3393ce6c85d562bdc265c0f876091d4664bf4c",
                            "8e51c886a598eacbf8550e0d689b9eded5f3e729ec0824d85e58b0fd0e5281e9"),
        }
        for host, expected in digests.items():
            for fixture, digest in zip(("task", "task_v2", "muse"), expected):
                with self.subTest(host=host, fixture=fixture):
                    task = self.task() if fixture == "task" else self.task_v2()
                    if fixture == "muse":
                        task["model_overrides"] = {key: {"model": MUSE_MODEL, "reasoning_effort": "low"}
                            for key in ("tech_lead", "publication_assignment", "simplification_assignment")}
                    old = reconstruct_execution_plan("RUN-1", task, {
                        "host": host, "catalog_revision": 10, "code_review_panel_version": 1,
                        "simplification_review_version": 1, "capability_projection_version": 1,
                    })
                    self.assertEqual(old["plan_digest"], digest)
                    self.assertEqual(old, reconstruct_execution_plan("RUN-1", task, old))
                    if fixture == "muse":
                        for selection in (assignment_for(old, "tech_lead"), old["publication_assignment"],
                                          old["simplification_assignment"]):
                            self.assertEqual(selection["dispatch_runtime"], "opencode-cli")

    def test_default_muse_nodes_allow_explicit_native_overrides(self):
        task = self.task_v2()
        default = build_execution_plan("RUN-1", task)
        nodes = ("impact_mapper", "design_research_architecture", "design_research_validation",
                 "code_reviewer_naming", "test_engineer")
        task["model_overrides"] = {node: {"model": "gpt-6.1-sol", "reasoning_effort": "high"}
                                   for node in nodes}
        plan = build_execution_plan("RUN-1", task)
        self.assertNotEqual(plan["plan_digest"], default["plan_digest"])
        for node in nodes:
            row = assignment_for(plan, node)
            self.assertEqual((row["model"], row["reasoning_effort"]), ("gpt-6.1-sol", "high"))
            self.assertNotIn("dispatch_runtime", row)
        self.assertEqual(plan, reconstruct_execution_plan("RUN-1", task, plan))

    def test_astra_remains_an_explicit_catalog(self):
        plan = build_execution_plan("RUN-1", self.task(), "medium", host="codex-astra")
        self.assertEqual(plan["host"], "codex-astra")
        by_key = {item["node_key"]: item for item in plan["assignments"]}
        self.assertEqual(plan["catalog_revision"], 13)
        self.assertEqual(by_key["tech_lead"]["model"], "gpt-6.3-astra")
        self.assertEqual(by_key["tech_lead"]["reasoning_effort"], "medium")
        self.assertEqual(by_key["tech_lead"]["dispatch_model"], "gpt-6.3-astra")
        self.assertEqual(by_key["impact_mapper"]["model"], "gpt-6.2-sol")
        self.assertEqual(by_key["impact_mapper"]["reasoning_effort"], "low")
        self.assertEqual(plan["supervisor_recommendation"]["model"], "gpt-6.3-astra")
        self.assertEqual(plan["publication_assignment"]["model"], "gpt-6.2-sol")
        self.assertEqual(plan["publication_assignment"]["reasoning_effort"], "low")

    def test_every_host_can_expand_the_class_matrix(self):
        for host in known_hosts():
            for size, roles in CLASS_ASSIGNMENTS.items():
                for role, (intelligence_class, effort) in roles.items():
                    model, resolved = resolve_assignment(host, intelligence_class, effort)
                    self.assertTrue(model, (host, size, role))
                    self.assertTrue(resolved, (host, size, role))

    def test_claude_catalog_recommends_exact_models_and_efforts(self):
        plan = build_execution_plan("RUN-1", self.task_v2(), host="claude")
        self.assertEqual(plan["catalog_revision"], 4)
        self.assertEqual(plan["supervisor_recommendation"], {
            "model": "claude-opus-5-5", "reasoning_effort": "high", "dispatch_model": "claude-opus-5-5",
        })
        self.assertEqual(plan["publication_assignment"], {
            "model": "claude-sonnet-5-5", "reasoning_effort": "low", "dispatch_model": "claude-sonnet-5-5",
        })
        assignments = {
            item["node_key"]: (item["model"], item["reasoning_effort"], item["dispatch_model"])
            for item in plan["assignments"]
        }
        self.assertEqual(assignments["impact_mapper"], ("claude-sonnet-5-5", "low", "claude-sonnet-5-5"))
        self.assertEqual(assignments["senior_engineer"], ("claude-opus-5-5", "medium", "claude-opus-5-5"))

    def test_claude_55_options_preserve_previous_catalog_digests(self):
        for host, revision, digest in (
            ("claude", 3, "2872b241695fa9ee062567d3bce2911b2cd0da989f751e2cbfc97750a30c40dc"),
            ("cursor", 4, "1e023755045a153b3d59db4c4e71b233167e9688fcf55de72c32f102a6afa963"),
        ):
            previous = reconstruct_execution_plan("RUN-1", self.task_v2(),
                                                  {"host": host, "catalog_revision": revision})
            self.assertEqual(previous["plan_digest"], digest)
            self.assertNotIn("claude-opus-5-5", previous["model_options"])
            for model in ("claude-sonnet-5-5", "claude-opus-5-5"):
                for effort in ("low", "medium", "high", "xhigh", "max"):
                    task = self.task_v2()
                    task["model_overrides"] = {"tech_lead": {"model": model, "reasoning_effort": effort}}
                    plan = build_execution_plan("RUN-1", task, host=host)
                    self.assertEqual(assignment_for(plan, "tech_lead")["model"], model)
                    self.assertEqual(reconstruct_execution_plan("RUN-1", task, plan), plan)
                    with self.assertRaisesRegex(ValueError, "MODEL_ASSIGNMENT_INVALID"):
                        reconstruct_execution_plan("RUN-1", task, previous)

    def test_historical_missing_host_keeps_codex_catalog(self):
        legacy = reconstruct_execution_plan("RUN-1", self.task(), {"host": "codex"}, "medium")
        self.assertEqual(reconstruct_execution_plan("RUN-1", self.task(), {}, "medium"), legacy)

    def test_astra_catalog_revision_two_core_assignments_for_both_task_versions(self):
        for task, size in ((task, size) for task in (self.task(), self.task_v2())
                           for size in ("small", "medium", "large")):
            default = reconstruct_execution_plan("RUN-1", task, {"host": "codex", "catalog_revision": 2}, size)
            astra = reconstruct_execution_plan("RUN-1", task, {"host": "codex-astra", "catalog_revision": 2}, size)
            self.assertEqual(astra["catalog_revision"], 2)
            self.assertNotEqual(astra["plan_digest"], default["plan_digest"])
            self.assertEqual(astra["minimum_route"], default["minimum_route"])
            self.assertEqual(astra["publication_assignment"], default["publication_assignment"])
            self.assertEqual(astra["supervisor_recommendation"], {
                "model": "gpt-6-astra", "reasoning_effort": "xhigh", "dispatch_model": "gpt-6-astra",
            })
            for original, selected in zip(default["assignments"], astra["assignments"]):
                expected = dict(original)
                if original["intelligence_class"] == "reasoning":
                    expected.update(model="gpt-6-astra", dispatch_model="gpt-6-astra")
                if original["node_key"] in {"tech_lead", "senior_engineer", "test_engineer"}:
                    expected.update(intelligence_class="reasoning", model="gpt-6-astra",
                                    dispatch_model="gpt-6-astra", reasoning_effort="low")
                if original["node_key"] in {"architect", "code_reviewer", "security_reviewer"}:
                    expected.update(intelligence_class="reasoning", model="gpt-6-astra",
                                    dispatch_model="gpt-6-astra", reasoning_effort="medium")
                self.assertEqual(selected, expected)

    def test_frozen_catalog_digests_remain_exact(self):
        task = {"schema_version": 1, "task_id": "CATALOG-COMPAT", "minimum_route": "full_delivery",
                "mandatory_impact_tags": [], "risk_level": "low"}
        digests = {
            "codex": ("17bfe0160948551e4221aa55eb72b86cc6618cb11dce867379788e6125dbf03e",
                      "8c9039c939b99b9bba57cd64732181daac5a32d7c8705c021e787d35804383f2",
                      "fe2f684917696ef47080eb9b40e17bfadcb0a075b204222d36fdc8f7b44f41e3"),
            "cursor": ("76daf3f9f53d336d30ca3fa65d694b2145fe953d66d50a7748c2eaa332ef46f0",
                       "6396dbcdbc2b33415b393e2441bf61ab187f918fb038418eb9b5e637a6bc388f",
                       "f256f89795d0731cd0de5ec49dfbbcbf1a8cb8983740e7e0399e9d0e5e00d6ad"),
            "codex-astra": ("7265a44577ffb1c7c4f67edfe5d849a5409453556479bb0382753e45793ac93c",
                            "54d8495428d739eeeca53aa151a1fb643f5b67b2e42afab2a73a03cd11cdea0e",
                            "a1f1a10b84d22a1d8a130fd40df9389bf87c9803f853a39f1fff059c2965274c"),
        }
        for host, expected in digests.items():
            for size, expected_digest in zip(("small", "medium", "large"), expected):
                plan = reconstruct_execution_plan("RUN-COMPAT", task, {"host": host}, size)
                self.assertNotIn("catalog_revision", plan)
                self.assertEqual(plan["plan_digest"], expected_digest, (host, size))
                current_task = {**task, "request_mode": "delivery"}
                self.assertNotEqual(build_execution_plan("RUN-COMPAT", current_task, size, host)["plan_digest"], plan["plan_digest"])

    def test_catalog_revision_markers_fail_closed(self):
        for host in known_hosts():
            revision = CURRENT_CATALOG_REVISIONS[host]
            invalid_markers = (None, True, False, float(revision), str(revision), 0,
                               revision + 1, [], {})
            for marker in invalid_markers:
                with self.subTest(host=host, marker=marker):
                    with self.assertRaisesRegex(ValueError, "CATALOG_REVISION_INVALID"):
                        reconstruct_execution_plan("RUN-1", self.task(),
                                                   {"host": host, "catalog_revision": marker})
            revised = reconstruct_execution_plan("RUN-1", self.task(),
                                                 {"host": host, "catalog_revision": revision,
                                                  "code_review_panel_version": 1,
                                                  "simplification_review_version": 1,
                                                  "capability_projection_version": 1,
                                                  "design_workflow_version": 1})
            self.assertEqual(revised, build_execution_plan("RUN-1", self.task(), host=host))

    def test_historical_delegation_plan_reconstructs_without_catalog_upgrade(self):
        from tests.test_reviewer_delegation import policy_config

        for task in (self.task(), self.task_v2()):
            task["reviewer_delegation"] = policy_config()
            legacy = reconstruct_execution_plan("RUN-1", task, {"host": "codex-astra"}, "small")
            rebuilt = reconstruct_execution_plan("RUN-1", task, legacy, "small")
            self.assertEqual(rebuilt, legacy)
            self.assertEqual(rebuilt["schema_version"], 2)
            self.assertNotIn("catalog_revision", rebuilt)
            with self.assertRaisesRegex(ValueError, "CODE_REVIEW_PANEL_EXTRA_REVIEWER_FORBIDDEN"):
                build_execution_plan("RUN-1", task, "small", "codex-astra")
            task["reviewer_delegation"]["assignments"][0]["role"] = "security_reviewer"
            candidate = build_execution_plan("RUN-1", task, "small", "codex-astra")
            self.assertEqual(candidate["reviewer_delegation_limits"], legacy["reviewer_delegation_limits"])
            self.assertNotEqual(candidate["plan_digest"], legacy["plan_digest"])

    def test_historical_retired_review_selection_reconstructs_but_new_plan_rejects_it(self):
        from tests.test_reviewer_delegation import policy_config

        task = self.task_v2()
        task["reviewer_delegation"] = policy_config()
        task["reviewer_delegation"]["assignments"][0]["model"] = "gpt-5.6-sol"
        plan = reconstruct_execution_plan("RUN-1", task, {"host": "codex-astra", "catalog_revision": 7})
        self.assertEqual(reconstruct_execution_plan("RUN-1", task, plan), plan)
        with self.assertRaisesRegex(ValueError, "MODEL_RETIRED"):
            build_execution_plan("RUN-1", task)

    def test_astra_medium_delegation_weight_is_model_specific(self):
        weights = supported_dispatch_weights()
        self.assertEqual(dispatch_weight_for("gpt-6-astra", "medium"), 3)
        self.assertEqual(weights[("gpt-6-astra", "medium")], 3)
        for pair in (("gpt-6-astra", "low"), ("gpt-5.6-sol", "medium")):
            self.assertIsNone(dispatch_weight_for(*pair))
            self.assertNotIn(pair, weights)

    def test_astra_assignments_reject_unapproved_efforts_and_catalogs(self):
        for effort in ("none", "minimal", "ultra", "inherited"):
            with self.subTest(effort=effort):
                with self.assertRaisesRegex(ValueError, "MODEL_ASSIGNMENT_INVALID"):
                    validate_model_assignment("tech_lead", "gpt-6-astra", effort, host="codex-astra")
        with self.assertRaisesRegex(ValueError, "MODEL_ASSIGNMENT_INVALID"):
            validate_model_assignment("tech_lead", "gpt-6-astra", "high", host="codex")

    def test_new_writers_are_reasoning_and_legacy_writers_remain_loadable(self):
        for host in known_hosts():
            for task in (self.task(), self.task_v2()):
                for size in ("small", "medium", "large"):
                    with self.subTest(host=host, task=task["schema_version"], size=size):
                        new = reconstruct_execution_plan("RUN-1", task, {"host": host, "catalog_revision": 1 if host == "claude" else 2}, size)
                        writer = assignment_for(new, "senior_engineer")
                        self.assertEqual(writer["intelligence_class"], "reasoning")
                        legacy = reconstruct_execution_plan("RUN-1", task, {"host": host}, size)
                        self.assertEqual(reconstruct_execution_plan("RUN-1", task, legacy, size), legacy)
                        recorded = assignment_for(legacy, "senior_engineer")
                        expected_class = CLASS_ASSIGNMENTS[size]["senior_engineer"][0]
                        self.assertEqual(recorded["intelligence_class"], expected_class)
                        for node in new["assignments"]:
                            if node["node_key"] != "senior_engineer" and host != "codex-astra":
                                self.assertEqual(node, assignment_for(legacy, node["node_key"]))

    def test_new_writer_validation_rejects_economy_even_with_valid_effort(self):
        for host in known_hosts():
            model, effort = resolve_assignment(host, "economy", "max")
            with self.subTest(host=host):
                with self.assertRaisesRegex(ValueError, "IMPLEMENTATION_REASONING_MODEL_REQUIRED"):
                    validate_new_plan_assignment("senior_engineer", model, effort, host)
                validate_model_assignment("senior_engineer", model, effort, host)
                plan = reconstruct_execution_plan("RUN-1", self.task(), {"host": host, "catalog_revision": 1 if host == "claude" else 2}, "small")
                writer = next(row for row in plan["assignments"] if row["node_key"] == "senior_engineer")
                writer.update(model=model, reasoning_effort=effort, intelligence_class="economy")
                with self.assertRaisesRegex(ValueError, "IMPLEMENTATION_REASONING_MODEL_REQUIRED"):
                    assignment_for(plan, "senior_engineer")

    def test_execution_plan_prefers_node_assignment_then_role_fallback(self):
        for size in SIZE_ASSIGNMENTS:
            assignments = {
                item["node_key"]: (item["model"], item["reasoning_effort"])
                for item in reconstruct_execution_plan("RUN-1", self.task(), {"host": "codex"}, size)["assignments"]
            }
            self.assertEqual(assignments["advisory_reviewer"], SIZE_ASSIGNMENTS[size]["advisory_reviewer"])
            self.assertEqual(assignments["supervisor_design_consolidation"], SIZE_ASSIGNMENTS[size]["supervisor"])
            self.assertEqual(assignments["supervisor_delivery_consolidation"], SIZE_ASSIGNMENTS[size]["supervisor"])

    def test_native_profile_defaults_match_or_require_external_dispatch(self):
        profile_roles = {
            "impact_mapper": "impact_mapper",
            "tech_lead": "tech_lead",
            "software_architect": "architect",
            "senior_engineer": "senior_engineer",
            "code_reviewer": "code_reviewer",
            "test_engineer": "test_engineer",
            "security_reviewer": "security_reviewer",
        }
        profile_root = Path(__file__).resolve().parents[1] / "profile-agents"
        assignments = {
            item["node_key"]: item
            for item in build_execution_plan("RUN-1", self.task(), "medium")["assignments"]
        }
        for profile_name, assignment_role in profile_roles.items():
            lines = (profile_root / (profile_name + ".toml")).read_text(encoding="utf-8").splitlines()
            effort_line = next(line for line in lines if line.startswith("model_reasoning_effort = "))
            effort = effort_line.split('"', 2)[1]
            self.assertFalse(any(line.startswith("model = ") for line in lines))
            self.assertIn("latest available Sol", "\n".join(lines))
            if assignments[assignment_role].get("dispatch_runtime") == "opencode-cli":
                # Native TOMLs cannot launch an external model. Their pins are not fallbacks.
                self.assertIn("Codex graph revision 11 uses Muse through OpenCode CLI.", "\n".join(lines))
                continue
            self.assertEqual(effort, assignments[assignment_role]["reasoning_effort"], profile_name)

    def test_delivery_only_plan_uses_route_aware_dispatch_metadata(self):
        assignments = {
            item["node_key"]: item
            for item in build_execution_plan("RUN-1", self.task_delivery_only())["assignments"]
        }
        for node_key in ("senior_engineer", "code_reviewer", "test_engineer"):
            self.assertEqual(
                assignments[node_key]["dispatch_when"],
                "delivery_only or full_delivery route",
            )

    def test_model_assignment_invariant_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "ECONOMY_REASONING_EFFORT_REQUIRED"):
            validate_model_assignment("impact_mapper", "gpt-5.6-luna", "high")
        with self.assertRaisesRegex(ValueError, "DESIGN_MODEL_REQUIRED"):
            validate_model_assignment("tech_lead", "gpt-5.6-luna", "max")
        with self.assertRaisesRegex(ValueError, "HOST_UNSUPPORTED"):
            validate_model_assignment("tech_lead", "gpt-5.6-sol", "medium", host="unknown")
        self.assertEqual(dispatch_weight_for("gpt-5.6-luna", "max", historical=True), 3)
        self.assertEqual(dispatch_weight_for("gpt-5.6-sol", "high", historical=True), 3)
        self.assertEqual(dispatch_weight_for("gpt-5.6-sol", "xhigh", historical=True), 4)
        self.assertEqual(dispatch_weight_for("gpt-5.6-sol", "max", historical=True), 5)
        self.assertIsNone(dispatch_weight_for("gpt-5.6-luna", "high"))

    def test_ids_are_stable_across_ordering(self):
        first = stable_id("RUN-1", "a" * 64, "branch", "architect", 0)
        second = stable_id("RUN-1", "a" * 64, "branch", "architect", 0)
        changed = stable_id("RUN-1", "a" * 64, "branch", "architect", 1)
        self.assertEqual(first, second)
        self.assertNotEqual(first, changed)

    @staticmethod
    def _member(branch_id, paths=None, services=None):
        return {
            "branch_id": branch_id,
            "resources": {
                "writable_paths": paths or [], "mutable_state_refs": [],
                "exclusive_device_refs": [], "services": services or [],
            },
        }

    def test_fanout_conflicts_require_transitive_ordering(self):
        members = [
            self._member("A", [{"path": "src", "scope": "subtree"}]),
            self._member("B", [{"path": "src/app.py", "scope": "exact"}]),
            self._member("C"),
        ]
        with self.assertRaisesRegex(ValueError, "FANOUT_UNORDERED_CONFLICT"):
            validate_fanout_ordering(members, [], case_sensitive=True)
        dependencies = [
            {"before_branch_id": "A", "after_branch_id": "C", "reason": "first"},
            {"before_branch_id": "C", "after_branch_id": "B", "reason": "then"},
        ]
        self.assertEqual(
            len(validate_fanout_ordering(members, dependencies, case_sensitive=True)), 2,
        )

    def test_fanout_rejects_cycles_and_over_capacity_antichains(self):
        service = {"ref": "gpu", "units": 1, "capacity": 1}
        members = [self._member("A", services=[service]), self._member("B", services=[service])]
        with self.assertRaisesRegex(ValueError, "FANOUT_CAPACITY_EXCEEDED"):
            validate_fanout_ordering(members, [], case_sensitive=True)
        ordered = [{"before_branch_id": "A", "after_branch_id": "B", "reason": "capacity"}]
        validate_fanout_ordering(members, ordered, case_sensitive=True)
        with self.assertRaisesRegex(ValueError, "FANOUT_CYCLE"):
            validate_fanout_ordering(
                members,
                ordered + [{"before_branch_id": "B", "after_branch_id": "A", "reason": "cycle"}],
                case_sensitive=True,
            )

    def test_fanout_case_policy_is_explicit(self):
        members = [
            self._member("A", [{"path": "src/Feature.py", "scope": "exact"}]),
            self._member("B", [{"path": "src/feature.py", "scope": "exact"}]),
        ]
        with self.assertRaisesRegex(ValueError, "FANOUT_UNORDERED_CONFLICT"):
            validate_fanout_ordering(members, [], case_sensitive=False)
        self.assertEqual(
            validate_fanout_ordering(members, [], case_sensitive=True), [],
        )
