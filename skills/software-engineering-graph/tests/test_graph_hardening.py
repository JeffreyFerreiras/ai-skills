import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from graph_engine.config import load_policy
from graph_engine.contracts import ContractError, validate_task_brief
from graph_engine.execution import build_execution_plan, reconstruct_execution_plan
from graph_engine.helper_register import (
    HelperRegister, HelperRegisterError, HelperReservationLedger, validate_allowance,
)
from graph_engine.hosts import MUSE_MODEL
from graph_engine.ids import canonical_bytes, sha256_bytes
from graph_engine.state import StateError
from graph_engine.validator import compute_timing
from graph_engine.checks import capture_source, receipt_eligibility
from graph_engine import checks as checks_module
from graph_engine import cli as cli_module

from tests.test_support import GraphCase
from tests.test_contracts import _validate_json_schema


class GraphHardeningTests(GraphCase):
    def test_format7_equivalent_review_recovery_across_delivery_repair(self):
        policy_path = self.repo / ".codex/engineering-graph.json"
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
        policy["required_checks"]["repo-check"]["argv"] = [sys.executable, "-c",
            "from pathlib import Path; a=Path('docs/source-a.txt').read_text(); "
            "b=Path('docs/source-b.txt').read_text(); assert a == b and a in {'initial', 'repaired'}"]
        policy_path.write_text(json.dumps(policy), encoding="utf-8")
        self.policy_bytes = policy_path.read_bytes()
        paths = ["docs/source-a.txt", "docs/source-b.txt"]
        for path in paths:
            (self.repo / path).write_text("initial", encoding="utf-8")
        task = self.task(route="fast_path")
        task["scope"] = {"included": ["repo:" + path for path in paths], "excluded": []}
        writes = [{"effect": "filesystem_write", "action": "edit", "target_ref": "repo:" + path} for path in paths]
        task["authority"]["capabilities"] = [
            {"effect": "filesystem_read", "action": "read", "target_ref": "repo:" + path} for path in paths] + writes + [
            {"effect": "command", "action": "run", "target_ref": "npm-run-check"}]
        self.initialize_task(task)
        self.impact("fast_path")
        # Synthetic role reports exercise the protocol; the local check reads both real files.
        failure_evidence = self.repo_artifact("failure", "synthetic-missing-review-skill")
        authorization_evidence = self.repo_artifact("delivery_review", "synthetic-equivalence-approval")
        block = self.control_manifest("block", "MISSING_REQUIRED_REVIEW_SKILL")
        for arguments in [("init",), ("add", "."),
                          ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "fixture")]:
            subprocess.run(["git", *arguments], cwd=self.repo, check=True, capture_output=True)
        coverage = self.inbox_manifest({"schema_version": 1, "kind": "check_coverage", "checks": [
            {"check_id": "repo-check", "relevant_inputs": paths, "complete": True}]})
        self.graphctl("evidence", "enable", "--run-id", "RUN-1", "--contract-version", "2",
                      "--coverage-manifest", str(coverage), "--op-id", "enable")
        selected = None
        preserved = {}
        authorizations = []
        writers = []

        def artifact_bytes(ref):
            with self.store.open_run("albanian-live-translate", "RUN-1") as connection:
                return connection.execute("SELECT content_json FROM artifacts WHERE ref=?", (ref,)).fetchone()[0]

        def ledger_snapshot():
            with self.store.open_run("albanian-live-translate", "RUN-1") as connection:
                return tuple(connection.iterdump())

        def checks(executor, writer, operation, predecessor=None):
            args = ["check", "run", "--run-id", "RUN-1", "--check-id", "repo-check",
                "--executor-branch-id", executor["branch_id"], "--executor-attempt-id", executor["attempt_id"],
                "--executor-claim-token", executor["claim_token"], "--source-branch-id", writer["branch_id"],
                "--source-attempt-id", writer["attempt_id"], "--source-claim-digest", writer["claim_digest"], "--op-id", operation]
            if predecessor:
                args += ["--replace-ref", predecessor]
            return self.graphctl(*args)

        for generation in range(2):
            writer = self.claim_raw()
            writers.append(writer)
            self.assertEqual(("senior_engineer", generation), (writer["node_key"], writer["generation"]))
            self.assertEqual(writes, [item for item in writer["effect_capabilities"] if item["effect"] == "filesystem_write"])
            if generation:
                for path in paths:
                    (self.repo / path).write_text("repaired", encoding="utf-8")
                before = ledger_snapshot()
                with self.assertRaisesRegex(StateError, "ATTEMPT_FENCE_MISMATCH"):
                    checks(writers[0], writers[0], "stale-writer", selected)
                self.assertEqual(before, ledger_snapshot())
            checked = checks(writer, writer, "writer-check-" + str(generation), selected)
            self.assertEqual("PASS", checked["outcome"])
            selected = checked["artifact_ref"]
            preserved[selected] = artifact_bytes(selected)
            self.success(writer, "IMPLEMENTED")
            self.advance("implementation", generation)
            fanout = next(item for item in self.graphctl("status", "--run-id", "RUN-1")["fanouts"]
                if item["stage"] == "delivery" and item["generation"] == generation)
            assessment = self.inbox_manifest({"schema_version": 1, "kind": "fanout_assessment", "run_id": "RUN-1",
                "fanout_id": fanout["fanout_id"], "members": [{"branch_id": member, "resources": {
                    "writable_paths": [], "mutable_state_refs": [], "exclusive_device_refs": [], "services": []}}
                    for member in fanout["member_branch_ids"]], "dependencies": [], "evidence": [authorization_evidence]})
            self.graphctl("record", "fanout-assessment", "--run-id", "RUN-1", "--fanout-id", fanout["fanout_id"],
                "--assessment-manifest", str(assessment), "--authority-ref", "authority:test", "--op-id", "assess-" + str(generation))
            reviewers = [self.claim_raw() for _ in range(5)]
            failed = next(item for item in reviewers if item["node_key"] == "code_reviewer_bug_hunter")
            self.assertEqual("review-agent", failed["code_review_assignment"]["required_skill"])
            self.assertNotIn("skill_override", failed["code_review_assignment"])
            self.record(failed, {"schema_version": 1, "run_id": "RUN-1", "branch_id": failed["branch_id"],
                "status": "failed", "output_kind": "delivery_review", "failure_code": "MISSING_REQUIRED_SKILL",
                "evidence": [failure_evidence]})
            self.graphctl("block", "--run-id", "RUN-1", "--reason-code", "MISSING_REQUIRED_REVIEW_SKILL",
                "--evidence-manifest", str(block), "--op-id", "block-" + str(generation))
            manifest = self._equivalent_review_authorization(failed, authorization_evidence)
            preserved[manifest["failure_result_ref"]] = artifact_bytes(manifest["failure_result_ref"])
            blocked = self.graphctl("status", "--run-id", "RUN-1")
            self.assertEqual("inspect_equivalent_review_authorization", blocked["next_action"]["recovery"]["next_step"])
            self.assertEqual("inspect_equivalent_review_authorization",
                self.graphctl("recovery", "show", "--run-id", "RUN-1")["blocked_recovery"]["next_step"])

            def recover(value, operation):
                path = self.inbox_manifest(value)
                return self.graphctl("recover", "--run-id", "RUN-1", "--branch-id", failed["branch_id"],
                    "--reason-code", manifest["reason_code"], "--authority-ref", manifest["authority_ref"],
                    "--recovery-manifest", str(path), "--op-id", operation)

            if generation:
                before = ledger_snapshot()
                with self.assertRaisesRegex(ContractError, "AUTHORIZATION_MISMATCH"):
                    recover(authorizations[0], "old-authorization")
                self.assertEqual(before, ledger_snapshot())
            else:
                invalid = {
                    "run_id": "WRONG-RUN", "task_digest": "a" * 64, "plan_digest": "b" * 64, "authority_ref": "authority:other",
                    "branch_id": writer["branch_id"], "failure_result_ref": "ledger:wrong#sha256=" + "a" * 64,
                    "prior_input_refs": [], "effect_capabilities_digest": "c" * 64,
                    "failure_evidence": [], "evidence": [], "replacement_skill": "other-review",
                    "required_skill": "other-review", "decision": "REJECT", "equivalence_basis": "automatic-fallback",
                }
                for field, value in invalid.items():
                    before = ledger_snapshot()
                    with self.subTest(field=field), self.assertRaises((StateError, ContractError)):
                        recover({**manifest, field: value}, "invalid-" + field)
                    self.assertEqual(before, ledger_snapshot())
                    self.assertEqual(blocked["state_revision"], self.graphctl("status", "--run-id", "RUN-1")["state_revision"])
                original = (self.repo / paths[0]).read_bytes()
                (self.repo / paths[0]).write_text("stale", encoding="utf-8")
                before = ledger_snapshot()
                with self.assertRaisesRegex(StateError, "REVIEW_SOURCE_CHANGED"):
                    recover(manifest, "stale-source")
                self.assertEqual(before, ledger_snapshot())
                self.assertEqual(blocked["state_revision"], self.graphctl("status", "--run-id", "RUN-1")["state_revision"])
                (self.repo / paths[0]).write_bytes(original)
            operation = "recover-" + str(generation)
            recovered = recover(manifest, operation)
            self.assertEqual("GRAPH_RECOVERED", recovered["code"])
            before = ledger_snapshot()
            self.assertEqual("REPLAYED", recover(manifest, operation)["code"])
            with self.assertRaisesRegex(StateError, "OPERATION_CONFLICT"):
                recover({**manifest, "decision": "REJECT"}, operation)
            self.assertEqual(before, ledger_snapshot())
            authorizations.append(manifest)
            self.graphctl("resume", "--run-id", "RUN-1", "--ack-degraded-permissions", "--ack-degraded-durability")
            architecture = next(item for item in self.graphctl("status", "--run-id", "RUN-1")["branches"]
                if item["node_key"] == "code_reviewer_architecture" and item["generation"] == generation)
            self.assertNotEqual("succeeded", architecture["status"])
            retried = self.claim_raw()
            self.assertEqual(failed["branch_id"], retried["branch_id"])
            self.assertNotEqual(failed["attempt_id"], retried["attempt_id"])
            self.assertEqual("bug-hunter-review", retried["code_review_assignment"]["required_skill"])
            self.assertEqual(failed["effect_capabilities"], retried["effect_capabilities"])
            before = ledger_snapshot()
            with self.assertRaisesRegex(StateError, "ATTEMPT_FENCE_MISMATCH"):
                self.record(failed, {"schema_version": 1, "run_id": "RUN-1", "branch_id": failed["branch_id"],
                    "status": "failed", "output_kind": "delivery_review", "failure_code": "MISSING_REQUIRED_SKILL", "evidence": [failure_evidence]})
            self.assertEqual(before, ledger_snapshot())
            reviewers = [item for item in reviewers if item["branch_id"] != failed["branch_id"]] + [retried]
            for reviewer in reviewers:
                artifact = self.repo_artifact("delivery_review", reviewer["node_key"] + "-" + str(generation))
                repair = generation == 0 and reviewer["node_key"] == "code_reviewer"
                if reviewer["node_key"] == "test_engineer":
                    before = ledger_snapshot()
                    with self.assertRaisesRegex(StateError, "CHECK_PREDECESSOR_CONFLICT"):
                        checks(reviewer, writer, "missing-predecessor-" + str(generation))
                    first_receipt = next(iter(preserved))
                    if selected != first_receipt:
                        with self.assertRaises(StateError):
                            checks(reviewer, writer, "stale-predecessor", first_receipt)
                    self.assertEqual(before, ledger_snapshot())
                    checked = checks(reviewer, writer, "tester-check-" + str(generation), selected)
                    self.assertEqual("PASS", checked["outcome"])
                    selected = checked["artifact_ref"]
                    preserved[selected] = artifact_bytes(selected)
                self.record(reviewer, {"schema_version": 1, "run_id": "RUN-1", "branch_id": reviewer["branch_id"],
                    "status": "succeeded", "output_kind": "delivery_review", "artifact_ref": artifact, "evidence": [],
                    "decision": "REVISE" if repair else "APPROVE",
                    "findings": [{"finding_id": "FIX-001", "disposition": "repair", "scope": "in_scope"}] if repair else []})
            self.advance("delivery_collection", generation)
            self.consolidation("delivery", "REPAIR" if generation == 0 else "ACCEPT", generation,
                dispositions=[{"finding_id": "FIX-001", "disposition": "repair"}] if generation == 0 else [])
            self.advance("delivery_consolidation", generation)
        acceptance = self.repo_artifact("acceptance_evidence", "acceptance-1")
        self.graphctl("record", "acceptance-evidence", "--run-id", "RUN-1", "--criterion-id", "AC-001",
            "--artifact-ref", acceptance["ref"], "--artifact-sha256", acceptance["sha256"], "--op-id", "acceptance")
        self.assertEqual("complete", self.graphctl("complete", "--run-id", "RUN-1", "--op-id", "complete")["status"])
        status = self.graphctl("status", "--run-id", "RUN-1")
        before = ledger_snapshot()
        with self.assertRaisesRegex(StateError, "TERMINAL_RUN"):
            recover(manifest, "forbidden-complete-recovery")
        self.assertEqual(before, ledger_snapshot())
        self.assertEqual(status, self.graphctl("status", "--run-id", "RUN-1"))
        self.assertEqual(1, next(item["used"] for item in status["budgets"] if item["budget_id"] == "delivery_repairs"))
        self.assertEqual([1, 1], [item["retry_count"] for item in status["branches"] if item["node_key"] == "code_reviewer_bug_hunter"])
        for ref, original in preserved.items():
            self.assertEqual(original, artifact_bytes(ref))
        self.assertEqual(["repaired", "repaired"], [(self.repo / path).read_text(encoding="utf-8") for path in paths])
        changes = subprocess.run(["git", "diff", "--name-only"], cwd=self.repo, check=True, capture_output=True, text=True).stdout.splitlines()
        self.assertEqual(paths, changes)
        print("FORMAT7_RECOVERY_TRACE " + json.dumps({"synthetic_role_reports": True,
            "status": status["status"], "generations": 2, "delivery_repairs_used": 1,
            "review_retry_counts": [1, 1], "exact_source_paths": changes,
            "source_sha256": {path: sha256_bytes((self.repo / path).read_bytes()) for path in paths},
            "preserved_artifacts": {ref: sha256_bytes(value.encode("utf-8")) for ref, value in preserved.items()},
            "check_outcomes": [item["outcome"] for item in status["check_evidence"]]}, sort_keys=True))

    def _equivalent_review_authorization(self, failed, authorization_evidence):
        with self.store.open_run("albanian-live-translate", "RUN-1") as connection:
            run = connection.execute("SELECT * FROM runs").fetchone()
            branch = connection.execute("SELECT * FROM nodes WHERE branch_id=?", (failed["branch_id"],)).fetchone()
            plan = connection.execute("SELECT * FROM execution_plans").fetchone()
            env = json.loads(branch["envelope_json"])
        manifest = {"schema_version": 1, "kind": "recovery_authorization", "run_id": "RUN-1",
            "branch_id": failed["branch_id"], "blocked_reason": "MISSING_REQUIRED_REVIEW_SKILL",
            "reason_code": "REVIEW_EQUIVALENT_SKILL_AUTHORIZED", "authority_ref": plan["authority_ref"],
            "task_digest": run["task_digest"], "plan_digest": plan["plan_digest"],
            "failure_result_ref": "ledger:" + failed["branch_id"] + "#sha256=" + branch["result_digest"],
            "required_skill": "review-agent", "replacement_skill": "bug-hunter-review", "decision": "APPROVE",
            "equivalence_basis": "user-authorized-equivalent-review",
            "prior_input_refs": sorted(item["ref"] for item in env["inputs"]),
            "effect_capabilities_digest": sha256_bytes(canonical_bytes(env["effect_capabilities"])),
            "failure_evidence": env["evidence"], "evidence": [authorization_evidence]}
        return manifest

    def test_selected_model_options_remain_recognizable_in_usage_context(self):
        from graph_engine.usage import _context, _empty_totals, _validate_binding

        for model in ("gpt-5.6-terra", "grok-4.7", "gemini-3.8-flash", "claude-fable-5-1",
                      "cursor-grok-4.6", "gpt-6-astra", "claude-sonnet-5-5", "claude-opus-5-5"):
            self.assertEqual(_context({"model": model, "effort": "medium"}),
                             {"model": model, "effort": "medium"})
        self.assertEqual(_context({"model": "untrusted-arbitrary-model", "effort": "medium"})["model"],
                         "unknown")
        for effort in ("low", "medium", "high", "xhigh", "max", "ultra"):
            context = _context({"model": "gpt-6.1-terra", "reasoning_effort": effort})
            self.assertEqual(context, {"model": "gpt-6.1-terra", "effort": effort})
            binding = {
                "usage_schema_version": 1, "binding_id": "g2-" + "a" * 24,
                "source_id": "a" * 64, "adapter": "codex_jsonl_v1", "branch_id": None,
                "attempt_id": None, "role": "senior_engineer", "phase": "implementation",
                "generation": 0, "start_offset": 0, "offset": 0, "prefix_sha256": "a" * 64,
                "previous": None, "observed": False, "closed": False, "broken": False,
                "diagnostics": [], "metric_partial": [], "boundary_kind": "baseline",
                "segments": [{"phase": "implementation", **context, "totals": _empty_totals()}],
            }
            _validate_binding(binding)
            binding["segments"][0]["model"] = "untrusted-arbitrary-model"
            with self.assertRaises(ValueError):
                _validate_binding(binding)

    def _assert_repair_packet_schema(self, packet):
        schema = json.loads((Path(__file__).parents[1] / "references/evidence-lifecycle.schema.json").read_text(encoding="utf-8"))
        _validate_json_schema(packet, schema, schema)
        with self.assertRaises(AssertionError):
            _validate_json_schema({**packet, "unexpected": True}, schema, schema)
        origin_fields = ("origin_kind", "origin_collection_id", "origin_consolidation_ref", "origin_reports")
        if "origin_kind" not in packet:
            for field in origin_fields:
                with self.subTest(partial_origin=field), self.assertRaises(AssertionError):
                    _validate_json_schema({**packet, field: "partial"}, schema, schema)
            return
        for field in origin_fields:
            missing = {key: value for key, value in packet.items() if key != field}
            with self.subTest(missing_origin=field), self.assertRaises(AssertionError):
                _validate_json_schema(missing, schema, schema)
        malformed = [
            {**packet, "origin_kind": "invented"},
            {**packet, "origin_collection_id": 1},
            {**packet, "origin_consolidation_ref": {**packet["origin_consolidation_ref"], "sha256": "bad"}},
            {**packet, "origin_reports": []},
        ]
        report = packet["origin_reports"][0]
        scoped_findings = [
            {"finding_id": "FIX-001", "disposition": "repair", "scope": "in_scope"},
            {"finding_id": "FIX-002", "disposition": "approve", "scope": "out_of_scope"},
        ]
        _validate_json_schema(
            {**packet, "origin_reports": [{**report, "findings": scoped_findings}]}, schema, schema,
        )
        for invalid_report in (
            {**report, "findings": [{"finding_id": "FIX-001", "disposition": "repair", "scope": "invented"}]},
            {key: value for key, value in report.items() if key != "attempt_id"},
            {**report, "unexpected": True},
            {**report, "attempt_id": None},
            {**report, "result_ref": {**report["result_ref"], "size_bytes": -1}},
            {**report, "artifact_ref": {**report["artifact_ref"], "unexpected": True}},
            {**report, "findings": [{"finding_id": "FIX-001", "disposition": "invented"}]},
            {**report, "evidence": [{"kind": "finding", "ref": "repo:missing", "sha256": "bad"}]},
        ):
            malformed.append({**packet, "origin_reports": [invalid_report]})
        for index, invalid in enumerate(malformed):
            with self.subTest(malformed_origin=index), self.assertRaises(AssertionError):
                _validate_json_schema(invalid, schema, schema)

    def test_stale_v1_receipt_can_enable_and_resume_without_waiving_integrity(self):
        self.initialize()
        source = self.repo / "docs/source.txt"
        source.write_text("A", encoding="utf-8")
        for arguments in [("init",), ("add", "docs/source.txt"),
                          ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "fixture")]:
            subprocess.run(["git", *arguments], cwd=self.repo, check=True, capture_output=True)
        receipt = self.graphctl("check", "run", "--run-id", "RUN-1", "--check-id", "repo-check", "--op-id", "legacy-check")
        source.write_text("B", encoding="utf-8")
        with self.assertRaisesRegex(StateError, "CHECK_EVIDENCE_PROVENANCE_INVALID"):
            self.graphctl("status", "--run-id", "RUN-1")
        coverage = self.inbox_manifest({"schema_version": 1, "kind": "check_coverage", "checks": [
            {"check_id": "repo-check", "relevant_inputs": ["docs/source.txt"], "complete": True}]})
        with self.store.open_run("albanian-live-translate", "RUN-1") as connection:
            original = connection.execute("SELECT content_json FROM artifacts WHERE ref=?", (receipt["artifact_ref"],)).fetchone()[0]
            connection.execute("UPDATE artifacts SET content_json='{}' WHERE ref=?", (receipt["artifact_ref"],))
            connection.commit()
        with self.assertRaises((StateError, ContractError)):
            self.graphctl("evidence", "enable", "--run-id", "RUN-1", "--contract-version", "2",
                          "--coverage-manifest", str(coverage), "--op-id", "invalid-enable")
        with self.store.open_run("albanian-live-translate", "RUN-1") as connection:
            connection.execute("UPDATE artifacts SET content_json=? WHERE ref=?", (original, receipt["artifact_ref"]))
            connection.commit()
        self.graphctl("evidence", "enable", "--run-id", "RUN-1", "--contract-version", "2",
                      "--coverage-manifest", str(coverage), "--op-id", "enable")
        self.graphctl("status", "--run-id", "RUN-1")
        self.graphctl("resume", "--run-id", "RUN-1", "--ack-degraded-permissions", "--ack-degraded-durability")
        with self.store.open_run("albanian-live-translate", "RUN-1") as connection:
            self.assertEqual(original, connection.execute("SELECT content_json FROM artifacts WHERE ref=?", (receipt["artifact_ref"],)).fetchone()[0])

    def test_declared_ignored_input_with_only_broad_authority_refuses_execution(self):
        task = self.task(route="fast_path")
        task["authority"]["capabilities"].append({"effect": "command", "action": "run", "target_ref": "npm-run-check"})
        self.initialize_task(task)
        self.impact("fast_path")
        writer = self.claim_raw()
        (self.repo / ".gitignore").write_text("docs/ignored-input.txt\n", encoding="utf-8")
        ignored = self.repo / "docs/ignored-input.txt"
        ignored.write_text("A", encoding="utf-8")
        for arguments in [("init",), ("add", "docs/engineering-graph.md"),
                          ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "fixture")]:
            subprocess.run(["git", *arguments], cwd=self.repo, check=True, capture_output=True)
        coverage = self.inbox_manifest({"schema_version": 1, "kind": "check_coverage", "checks": [
            {"check_id": "repo-check", "relevant_inputs": ["docs/ignored-input.txt"], "complete": True}]})
        self.graphctl("evidence", "enable", "--run-id", "RUN-1", "--contract-version", "2",
                      "--coverage-manifest", str(coverage), "--op-id", "enable")
        with patch("graph_engine.cli.run_check") as execute_check:
            for value in ("A", "B"):
                ignored.write_text(value, encoding="utf-8")
                with self.assertRaisesRegex(StateError, "SOURCE_UNVERIFIABLE"):
                    self.graphctl("check", "run", "--run-id", "RUN-1", "--check-id", "repo-check",
                                  "--executor-branch-id", writer["branch_id"], "--executor-attempt-id", writer["attempt_id"],
                                  "--executor-claim-token", writer["claim_token"], "--source-branch-id", writer["branch_id"],
                                  "--source-attempt-id", writer["attempt_id"], "--source-claim-digest", writer["claim_digest"],
                                  "--op-id", "check-" + value)
            execute_check.assert_not_called()
        policy, _ = load_policy(self.repo)
        first = capture_source(self.repo, policy, ["docs/ignored-input.txt"], known_inputs=["docs/ignored-input.txt"])
        ignored.write_text("C", encoding="utf-8")
        self.assertNotEqual(first["sha256"], capture_source(self.repo, policy, ["docs/ignored-input.txt"], known_inputs=["docs/ignored-input.txt"])["sha256"])

    def test_format7_retry_packet_retains_failure_and_rejects_scope_expansion(self):
        self.initialize()
        coverage = self.inbox_manifest({"schema_version": 1, "kind": "check_coverage", "checks": [
            {"check_id": "repo-check", "relevant_inputs": ["docs/engineering-graph.md"], "complete": True}]})
        self.graphctl("evidence", "enable", "--run-id", "RUN-1", "--contract-version", "2",
                      "--coverage-manifest", str(coverage), "--op-id", "enable")
        first = self.claim_raw()
        timeout = self.control_manifest("timeout", "WORKER_TIMEOUT", {"branch_id": first["branch_id"]})
        payload = json.loads(timeout.read_text(encoding="utf-8"))
        payload.update({"attempt_id": first["attempt_id"], "claim_digest": first["claim_digest"]})
        timeout.write_text(json.dumps(payload), encoding="utf-8")
        self.graphctl("record", "timeout", "--run-id", "RUN-1", "--branch-id", first["branch_id"],
                      "--attempt-id", first["attempt_id"], "--claim-token", first["claim_token"],
                      "--reason-code", "WORKER_TIMEOUT", "--evidence-manifest", str(timeout), "--op-id", "timeout")
        judgment = {"schema_version": 1, "kind": "repair_judgment", "cause": "infrastructure",
                    "failed_criterion_ids": ["AC-001"], "authorized_scope": []}
        def retry(value, operation):
            path = self.inbox_manifest(value)
            return self.graphctl("record", "retry", "--run-id", "RUN-1", "--branch-id", first["branch_id"],
                                 "--reason-code", "RETRY", "--repair-manifest", str(path), "--op-id", operation)
        with self.assertRaisesRegex(ContractError, "UNKNOWN_CRITERION"):
            retry({**judgment, "failed_criterion_ids": ["AC-999"]}, "bad-criterion")
        with self.assertRaisesRegex(ContractError, "AUTHORITY_EXCEEDED"):
            retry({**judgment, "authorized_scope": [{"effect": "filesystem_write", "action": "edit", "target_ref": "repo:src/"}]}, "bad-scope")
        retry(judgment, "retry")
        second = self.claim_raw()
        with self.store.open_run("albanian-live-translate", "RUN-1") as connection:
            packets = [json.loads(connection.execute("SELECT content_json FROM artifacts WHERE ref=?", (item["ref"],)).fetchone()[0])
                       for item in second["inputs"] if item["kind"] == "failure"]
        self.assertEqual(first["attempt_id"], packets[-1]["attempt_id"])
        self.assertEqual(["AC-001"], packets[-1]["failed_criterion_ids"])
        self.assertEqual(["supervisor"], packets[-1]["return_gates"])
        self.assertNotEqual(first["attempt_id"], second["attempt_id"])
        self._assert_repair_packet_schema(packets[-1])

    def test_three_checks_across_repair_keep_independent_initial_slots(self):
        self._exercise_repair_checks(stale_reviews=False)

    def test_stale_reviews_can_repair_and_deliver_packet_to_next_writer(self):
        self._exercise_repair_checks(stale_reviews=True)

    def _exercise_repair_checks(self, stale_reviews):
        policy_path = self.repo / ".codex/engineering-graph.json"
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
        policy["schema_version"] = 2
        policy["implementation_roots"] = ["src/", "scripts/"]
        for check_id in ("unit", "integration"):
            command_id = "fixture-" + check_id
            policy["required_checks"][check_id] = {"command_id": command_id, "mandatory": True,
                                                  "argv": [sys.executable, "-c", "pass"], "timeout_seconds": 30}
            for role in ("senior_engineer", "test_engineer"):
                policy["role_capabilities"][role].append({"effect": "command", "action": "run", "target_ref": command_id})
        policy_path.write_text(json.dumps(policy), encoding="utf-8")
        self.policy_bytes = policy_path.read_bytes()
        task = self.task(route="fast_path")
        task["required_check_ids"] = sorted(policy["required_checks"])
        task["authority"]["capabilities"] += [{"effect": "filesystem_write", "action": "edit", "target_ref": "repo:docs/"}]
        task["authority"]["capabilities"] += [{"effect": "command", "action": "run", "target_ref": check["command_id"]} for check in policy["required_checks"].values()]
        self.initialize_task(task)
        self.impact("fast_path")
        assessment_evidence = self.repo_artifact("finding", "assessment-before-checks")
        for arguments in [("init",), ("add", "docs/engineering-graph.md"),
                          ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "fixture")]:
            subprocess.run(["git", *arguments], cwd=self.repo, check=True, capture_output=True)
        coverage = self.inbox_manifest({"schema_version": 1, "kind": "check_coverage", "checks": [
            {"check_id": key, "relevant_inputs": ["docs/engineering-graph.md"], "complete": True} for key in task["required_check_ids"]]})
        self.graphctl("evidence", "enable", "--run-id", "RUN-1", "--contract-version", "2", "--coverage-manifest", str(coverage), "--op-id", "enable")
        selected = {}
        finding_ids = {
            "code_reviewer": "FIX-001", "code_reviewer_architecture": "FIX-002",
            "code_reviewer_naming": "FIX-003", "code_reviewer_bug_hunter": "FIX-004", "test_engineer": "FIX-005",
        }
        observation = {"finding_id": "FIX-901", "disposition": "approve", "scope": "out_of_scope"}
        def checks(executor, writer, generation):
            for check_id in task["required_check_ids"]:
                args = ["check", "run", "--run-id", "RUN-1", "--check-id", check_id,
                        "--executor-branch-id", executor["branch_id"], "--executor-attempt-id", executor["attempt_id"],
                        "--executor-claim-token", executor["claim_token"], "--source-branch-id", writer["branch_id"],
                        "--source-attempt-id", writer["attempt_id"], "--source-claim-digest", writer["claim_digest"],
                        "--op-id", "check-{}-{}-{}".format(generation, executor["node_key"], check_id)]
                if check_id in selected:
                    args += ["--replace-ref", selected[check_id]]
                result = self.graphctl(*args)
                self.assertEqual("PASS", result["outcome"])
                selected[check_id] = result["artifact_ref"]
        for generation in range(2):
            writer = self.claim_raw()
            self.assertEqual("senior_engineer", writer["node_key"])
            if generation == 1:
                with self.store.open_run("albanian-live-translate", "RUN-1") as connection:
                    packets = [json.loads(connection.execute("SELECT content_json FROM artifacts WHERE ref=?", (item["ref"],)).fetchone()[0])
                               for item in writer["inputs"] if item["kind"] == "failure"]
                self.assertEqual(1, len(packets))
                packet = packets[0]
                self._assert_repair_packet_schema(packet)
                self.assertEqual("supervisor_delivery_consolidation", packet["origin_gate"])
                self.assertEqual(2, packet["remaining_allowances"]["delivery_repairs"])
                self.assertEqual("unknown", packet["cause"])
                self.assertEqual([], packet["failed_criterion_ids"])
                self.assertEqual(5, len(packet["origin_reports"]))
                self.assertIn("FIX-001", str(packet["origin_reports"]))
                code_origin = next(item for item in packet["origin_reports"] if observation in item["observations"])
                self.assertEqual(["FIX-001"], [item["finding_id"] for item in code_origin["findings"]])
                self.assertEqual([observation], code_origin["observations"])
                self.assertNotIn("FIX-901", str([item["findings"] for item in packet["origin_reports"]]))
                self.assertEqual([item for item in writer["effect_capabilities"] if item["effect"].startswith("filesystem")], packet["authorized_scope"])
            checks(writer, writer, generation)
            self.success(writer, "IMPLEMENTED")
            outputs = [{"path": "docs/artifacts/{}-{}.json".format(key, generation), "purpose": "review_report",
                        "producer_node_key": key, "artifact_kind": "delivery_review"} for key in (
                            "code_reviewer", "code_reviewer_architecture", "code_reviewer_naming", "code_reviewer_bug_hunter", "test_engineer")]
            outputs.append({"path": "docs/artifacts/acceptance-{}.json".format(generation), "purpose": "acceptance_wrapper",
                            "producer_node_key": "supervisor_delivery_consolidation", "artifact_kind": "acceptance_evidence"})
            output_plan = self.inbox_manifest({"schema_version": 1, "kind": "generated_output_plan", "outputs": outputs})
            join = self.open_join("implementation", generation)
            self.graphctl("join", "advance", "--run-id", "RUN-1", "--join-id", join["join_id"],
                          "--generated-output-plan", str(output_plan), "--op-id", "boundary-" + str(generation))
            fanout = next(item for item in self.graphctl("status", "--run-id", "RUN-1")["fanouts"] if item["stage"] == "delivery" and item["generation"] == generation)
            assessment = self.inbox_manifest({"schema_version": 1, "kind": "fanout_assessment", "run_id": "RUN-1",
                "fanout_id": fanout["fanout_id"], "members": [{"branch_id": member, "resources": {
                    "writable_paths": [], "mutable_state_refs": [], "exclusive_device_refs": [], "services": []}}
                    for member in fanout["member_branch_ids"]], "dependencies": [], "evidence": [assessment_evidence]})
            self.graphctl("record", "fanout-assessment", "--run-id", "RUN-1", "--fanout-id", fanout["fanout_id"],
                          "--assessment-manifest", str(assessment), "--authority-ref", "authority:test", "--op-id", "assess-" + str(generation))
            tester = None
            reviewers = [self.claim_raw() for _ in range(5)]
            if stale_reviews and generation == 0:
                (self.repo / "docs/new-source.txt").write_text("changed during reviews", encoding="utf-8")
            for reviewer in reviewers:
                artifact = self.repo_artifact("delivery_review", reviewer["node_key"] + "-" + str(generation))
                repair = generation == 0 and (reviewer["node_key"] == "code_reviewer" or stale_reviews)
                findings = [{"finding_id": finding_ids[reviewer["node_key"]], "disposition": "repair"}] if repair else []
                if generation == 0 and reviewer["node_key"] == "code_reviewer":
                    findings.append(observation)
                self.record(reviewer, {"schema_version": 1, "run_id": "RUN-1", "branch_id": reviewer["branch_id"],
                    "status": "succeeded", "output_kind": "delivery_review", "artifact_ref": artifact, "evidence": [],
                    "findings": findings,
                    "decision": "REVISE" if repair or (stale_reviews and generation == 0) else "APPROVE"})
                if reviewer["node_key"] == "test_engineer":
                    tester = reviewer
            if not stale_reviews or generation != 0:
                checks(tester, writer, generation)
            if generation == 0:
                self.advance("delivery_collection")
                dispositions = [{"finding_id": key, "disposition": "repair"} for key in (sorted(finding_ids.values()) if stale_reviews else ["FIX-001"])]
                dispositions.append({"finding_id": observation["finding_id"], "disposition": "approve"})
                self.consolidation("delivery", "REPAIR", dispositions=dispositions)
                self.advance("delivery_consolidation")
                recovery = self.graphctl("recovery", "show", "--run-id", "RUN-1")
                self.assertTrue(any(packet.get("origin_kind") == "delivery_review" for packet in recovery["packets"]))
        status = self.graphctl("status", "--run-id", "RUN-1")
        self.assertEqual(1, next(item["used"] for item in status["budgets"] if item["budget_id"] == "delivery_repairs"))
        self.assertEqual(9 if stale_reviews else 12, len(status["evidence_lifecycle"]["reservations"]))
        self.assertTrue(all(item["repeat_cost"] == 0 for item in status["evidence_lifecycle"]["reservations"]))
        self.advance("delivery_collection", 1)
        self.consolidation("delivery", "ACCEPT", 1)
        self.advance("delivery_consolidation", 1)
        artifact = self.repo_artifact("acceptance_evidence", "acceptance-1")
        self.graphctl("record", "acceptance-evidence", "--run-id", "RUN-1", "--criterion-id", "AC-001",
                      "--artifact-ref", artifact["ref"], "--artifact-sha256", artifact["sha256"], "--op-id", "acceptance")
        self.assertEqual("complete", self.graphctl("complete", "--run-id", "RUN-1", "--op-id", "complete")["status"])

    def test_planning_constraints_project_only_applicable_active_records(self):
        self._exercise_constraint_claim(assigned_scope=True)

    def test_worker_constraints_exclude_broad_read_access_without_assigned_scope(self):
        self._exercise_constraint_claim(assigned_scope=False)

    def _exercise_constraint_claim(self, assigned_scope):
        def evidence(name, payload):
            path = self.repo / "docs/artifacts" / (name + ".json")
            path.write_text(json.dumps(payload), encoding="utf-8")
            return "repo:docs/artifacts/" + path.name + "#sha256=" + sha256_bytes(path.read_bytes())
        finding = evidence("confirmed", {"finding_id": "ARCH-001", "status": "confirmed"})
        accepted = evidence("accepted", {"finding_id": "ARCH-001", "status": "accepted"})
        base = {"id": "constraint-1", "revision": 1, "statement": "Verify covered inputs", "rationale": "Confirmed repair",
                "state": "active", "repository_id": "albanian-live-translate", "paths": ["docs/"], "roles": ["tech_lead", "senior_engineer"],
                "acceptance_ids": ["AC-001"], "finding_id": "ARCH-001", "confirmed_finding_ref": finding,
                "accepted_fix_ref": accepted, "authority_ref": "authority:test", "invalidation_reason": None, "supersedes": []}
        bundle = {"schema_version": 1, "kind": "planning_constraints", "records": [
            base, {**base, "id": "unrelated", "paths": ["src/"]},
            {**base, "id": "invalidated", "state": "invalidated", "invalidation_reason": "No longer applies"}]}
        bundle_path = self.repo / "docs/artifacts/constraints.json"
        bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
        task = self.task(route="full_delivery" if assigned_scope else "fast_path")
        if assigned_scope:
            task["scope"] = {"included": ["repo:docs/"], "excluded": []}
        task["evidence_paths"].append("repo:docs/artifacts/constraints.json")
        task["constraints"].append("planning-constraints:v1:" + sha256_bytes(bundle_path.read_bytes()))
        self.initialize_task(task)
        with self.assertRaisesRegex(StateError, "EVIDENCE_ENABLE_REQUIRED"):
            self.claim_raw()
        coverage = self.inbox_manifest({"schema_version": 1, "kind": "check_coverage", "checks": [
            {"check_id": "repo-check", "relevant_inputs": ["docs/engineering-graph.md"], "complete": True}]})
        self.graphctl("evidence", "enable", "--run-id", "RUN-1", "--contract-version", "2", "--coverage-manifest", str(coverage), "--op-id", "enable")
        self.impact("full_delivery" if assigned_scope else "fast_path")
        lead = self.claim()
        self.assertEqual("tech_lead" if assigned_scope else "senior_engineer", lead["node_key"])
        projections = []
        with self.store.open_run("albanian-live-translate", "RUN-1") as connection:
            for item in lead["inputs"]:
                row = connection.execute("SELECT content_json FROM artifacts WHERE ref=?", (item["ref"],)).fetchone()
                payload = json.loads(row[0] or "{}")
                if payload.get("kind") == "planning_constraint_projection":
                    projections.append(payload)
        self.assertEqual(["constraint-1"] if assigned_scope else [], [item["id"] for item in projections[0]["records"]])
        if not assigned_scope:
            self.assertEqual([], projections[0]["scope_paths"])
            self.assertTrue(any(item["reason"] == "unresolved_scope" for item in projections[0]["diagnostics"]))
        self.assertFalse(any(item["ref"].startswith("repo:docs/artifacts/constraints.json") for item in lead["inputs"]))
        bundle_path.write_text(json.dumps({**bundle, "records": []}), encoding="utf-8")
        with self.assertRaises((ContractError, StateError)):
            self.graphctl("status", "--run-id", "RUN-1")

    def test_review_binding_allows_declared_reports_but_rejects_later_source(self):
        task = self.task(route="fast_path")
        task["authority"]["capabilities"] += [
            {"effect": "command", "action": "run", "target_ref": "npm-run-check"},
            {"effect": "filesystem_write", "action": "edit", "target_ref": "repo:docs/"}]
        self.initialize_task(task)
        self.impact("fast_path")
        writer = self.claim_raw()
        assessment_evidence = self.repo_artifact("finding", "assessment-before-boundary")
        self.success(writer, "IMPLEMENTED")
        for arguments in [("init",), ("add", "docs/engineering-graph.md"),
                          ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "fixture")]:
            subprocess.run(["git", *arguments], cwd=self.repo, check=True, capture_output=True)
        coverage = self.inbox_manifest({"schema_version": 1, "kind": "check_coverage", "checks": [
            {"check_id": "repo-check", "relevant_inputs": ["docs/engineering-graph.md"], "complete": True}]})
        self.graphctl("evidence", "enable", "--run-id", "RUN-1", "--contract-version", "2", "--coverage-manifest", str(coverage), "--op-id", "enable")
        output_plan = self.inbox_manifest({"schema_version": 1, "kind": "generated_output_plan", "outputs": [
            {"path": "docs/artifacts/" + key + ".json", "purpose": "review_report", "producer_node_key": key,
             "artifact_kind": "delivery_review"} for key in (
                 "code_reviewer", "code_reviewer_architecture", "code_reviewer_naming", "code_reviewer_bug_hunter", "test_engineer")]})
        join = self.open_join("implementation")
        self.graphctl("join", "advance", "--run-id", "RUN-1", "--join-id", join["join_id"],
                      "--generated-output-plan", str(output_plan), "--op-id", "review-boundary")
        fanout = next(item for item in self.graphctl("status", "--run-id", "RUN-1")["fanouts"] if item["stage"] == "delivery")
        assessment = self.inbox_manifest({"schema_version": 1, "kind": "fanout_assessment", "run_id": "RUN-1",
            "fanout_id": fanout["fanout_id"], "members": [{"branch_id": member, "resources": {
                "writable_paths": [], "mutable_state_refs": [], "exclusive_device_refs": [], "services": []}}
                for member in fanout["member_branch_ids"]], "dependencies": [], "evidence": [assessment_evidence]})
        self.graphctl("record", "fanout-assessment", "--run-id", "RUN-1", "--fanout-id", fanout["fanout_id"],
                      "--assessment-manifest", str(assessment), "--authority-ref", "authority:test", "--op-id", "assess")
        refs = []
        for _ in range(5):
            reviewer = self.claim_raw()
            refs.append(next(item["ref"] for item in reviewer["inputs"] if item["kind"] == "evidence_manifest"))
            artifact = self.repo_artifact("delivery_review", reviewer["node_key"])
            self.record(reviewer, {"schema_version": 1, "run_id": "RUN-1", "branch_id": reviewer["branch_id"],
                "status": "succeeded", "output_kind": "delivery_review", "artifact_ref": artifact,
                "evidence": [], "findings": [], "decision": "APPROVE"})
        self.assertEqual(len(set(refs)), 1)
        self.advance("delivery_collection")
        collection = next(item for item in self.graphctl("status", "--run-id", "RUN-1")["joins"] if item["join_key"] == "delivery_collection")
        draft = self.graphctl("consolidation", "draft", "--run-id", "RUN-1", "--join-id", collection["join_id"])
        self.assertEqual("ACCEPT", draft["manifest"]["outcome"])
        self.assertEqual({}, draft["unresolved_issue_identities"])
        self.consolidation("delivery", "ACCEPT")
        (self.repo / "docs" / "new-source.txt").write_text("B", encoding="utf-8")
        with self.assertRaisesRegex(StateError, "REVIEW_SOURCE_CHANGED"):
            self.advance("delivery_consolidation")

    def test_format7_check_replacement_token_fence_and_budget(self):
        policy_path = self.repo / ".codex/engineering-graph.json"
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
        policy["required_checks"]["repo-check"]["argv"] = [sys.executable, "-c",
            "from pathlib import Path; p=Path('docs/check-mode.txt'); mode=p.read_text(); "
            "p.write_text('0') if mode == 'mutate' else None; raise SystemExit(1 if mode == 'fail' else 0)"]
        policy_path.write_text(json.dumps(policy), encoding="utf-8")
        self.policy_bytes = policy_path.read_bytes()
        mode = self.repo / "docs/check-mode.txt"
        mode.write_text("fail", encoding="utf-8")
        task = self.task(route="fast_path")
        task["authority"]["capabilities"].append({"effect": "command", "action": "run", "target_ref": "npm-run-check"})
        self.initialize_task(task)
        self.impact("fast_path")
        writer = self.claim_raw()
        for arguments in [("init",), ("add", "docs/engineering-graph.md"),
                          ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "fixture")]:
            subprocess.run(["git", *arguments], cwd=self.repo, check=True, capture_output=True)
        manifest = self.inbox_manifest({"schema_version": 1, "kind": "check_coverage", "checks": [
            {"check_id": "repo-check", "relevant_inputs": ["docs/"], "complete": True}]})
        self.graphctl("evidence", "enable", "--run-id", "RUN-1", "--contract-version", "2",
                      "--coverage-manifest", str(manifest), "--op-id", "enable")
        def run(operation, token, predecessor=None):
            arguments = ["check", "run", "--run-id", "RUN-1", "--check-id", "repo-check", "--op-id", operation,
                         "--executor-branch-id", writer["branch_id"], "--executor-attempt-id", writer["attempt_id"],
                         "--executor-claim-token", token, "--source-branch-id", writer["branch_id"],
                         "--source-attempt-id", writer["attempt_id"], "--source-claim-digest", writer["claim_digest"]]
            if predecessor:
                arguments.extend(["--replace-ref", predecessor])
            return self.graphctl(*arguments)
        with self.assertRaisesRegex(StateError, "ATTEMPT_FENCE_MISMATCH"):
            run("first", writer["claim_digest"])
        first = run("first", writer["claim_token"])
        self.assertEqual("FAIL", first["outcome"])
        self.assertEqual("REPLAYED", run("first", writer["claim_token"])["code"])
        with self.assertRaisesRegex(StateError, "ATTEMPT_FENCE_MISMATCH"):
            run("first", "wrong")
        mode.write_text("0", encoding="utf-8")
        second = run("second", writer["claim_token"], first["artifact_ref"])
        self.assertEqual("PASS", second["outcome"])
        self.assertNotEqual(first["artifact_ref"], second["artifact_ref"])
        budgets = self.graphctl("status", "--run-id", "RUN-1")["budgets"]
        self.assertEqual(1, next(item["used"] for item in budgets if item["budget_id"] == "delivery_repairs"))
        with patch("graph_engine.cli.run_check", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                run("interrupted", writer["claim_token"], second["artifact_ref"])
        with self.assertRaisesRegex(StateError, "CHECK_EXECUTION_UNKNOWN"):
            run("interrupted", writer["claim_token"], second["artifact_ref"])
        status = self.graphctl("status", "--run-id", "RUN-1")
        reservation = next(item for item in status["evidence_lifecycle"]["reservations"] if item["state"] == "open")
        self.graphctl("check", "abandon", "--run-id", "RUN-1", "--reservation-id", reservation["reservation_id"],
                      "--reason", "Original fixture process stopped", "--op-id", "abandon")
        mode.write_text("mutate", encoding="utf-8")
        third = run("after-abandon", writer["claim_token"], second["artifact_ref"])
        with self.assertRaisesRegex(StateError, "BUDGET_LIMIT"):
            run("exhausted", writer["claim_token"], third["artifact_ref"])
        with self.store.open_run("albanian-live-translate", "RUN-1") as connection:
            receipt = json.loads(connection.execute("SELECT content_json FROM artifacts WHERE ref=?", (third["artifact_ref"],)).fetchone()[0])
            self.assertEqual("source_changed", receipt["validity"])
            rows = connection.execute("SELECT e.detail_json,o.response_json FROM events e JOIN operations o ON o.operation_id=e.source_id AND o.run_id=e.run_id WHERE e.run_id='RUN-1' AND e.event_type LIKE 'check.%'").fetchall()
            self.assertTrue(rows)
            self.assertNotIn(writer["claim_token"], json.dumps([list(row) for row in rows]))

    def test_source_capture_hashes_untracked_content_and_rejects_missing_git(self):
        policy, _ = load_policy(self.repo)
        with self.assertRaisesRegex(StateError, "SOURCE_UNVERIFIABLE"):
            capture_source(self.repo, policy, ["docs/"])
        def git(*arguments):
            subprocess.run(["git", *arguments], cwd=self.repo, check=True, capture_output=True)
        git("init")
        git("add", "docs/engineering-graph.md")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "fixture")
        path = self.repo / "docs" / "untracked.txt"
        path.write_text("first", encoding="utf-8")
        first = capture_source(self.repo, policy, ["docs/"])
        path.write_text("second", encoding="utf-8")
        self.assertNotEqual(first["sha256"], capture_source(self.repo, policy, ["docs/"])["sha256"])

    def test_source_capture_rejects_head_movement_with_unchanged_paths(self):
        def git(*arguments):
            subprocess.run(["git", *arguments], cwd=self.repo, check=True, capture_output=True)

        git("init")
        git("add", "docs/engineering-graph.md")
        commit = ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit")
        git(*commit, "-m", "initial")
        policy, _ = load_policy(self.repo)
        snapshot = checks_module.safe_file_snapshot

        def advance_head(*args):
            git(*commit, "--allow-empty", "-m", "advance HEAD without changing files")
            return snapshot(*args)

        with patch.object(checks_module, "safe_file_snapshot", side_effect=advance_head):
            with self.assertRaisesRegex(StateError, "SOURCE_UNVERIFIABLE"):
                capture_source(self.repo, policy, ["docs/engineering-graph.md"])

    def test_evidence_enable_preserves_historical_task_and_plan(self):
        initialized = self.initialize()
        task_bytes = (self.repo / "docs/task.json").read_bytes()
        manifest = self.inbox_manifest({"schema_version": 1, "kind": "check_coverage", "checks": [
            {"check_id": "repo-check", "relevant_inputs": ["docs/"], "complete": True}]})
        result = self.graphctl("evidence", "enable", "--run-id", "RUN-1", "--contract-version", "2",
                               "--coverage-manifest", str(manifest), "--op-id", "enable")
        self.assertEqual(7, result["state_schema_version"])
        status = self.graphctl("status", "--run-id", "RUN-1")
        self.assertEqual(initialized["execution_plan_digest"], status["execution_plan"]["plan_digest"])
        self.assertEqual(task_bytes, (self.repo / "docs/task.json").read_bytes())

    def setUp(self):
        super().setUp()
        policy_path = self.repo / ".codex" / "engineering-graph.json"
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
        policy["limits"]["branch_lease_seconds"] = 30
        policy["required_checks"]["repo-check"]["argv"] = [sys.executable, "-c", "import sys; sys.exit(0)"]
        policy_path.write_text(json.dumps(policy), encoding="utf-8")
        self.policy_bytes = policy_path.read_bytes()

    def _record_mapper(self, branch, route="full_delivery", tags=None):
        evidence = self.repo_artifact("finding", "impact-evidence")
        manifest = {
            "schema_version": 1,
            "task_id": "TASK-1",
            "route_label": route,
            "impact_tags": sorted(tags or []),
            "evidence_refs": [evidence["ref"]],
            "attempt_id": branch["attempt_id"],
            "claim_digest": sha256_bytes(branch["claim_token"].encode("utf-8")),
        }
        self.counter += 1
        path = self.inbox_manifest(manifest)
        return self.graphctl(
            "record", "branch-result", "--run-id", "RUN-1", "--branch-id", branch["branch_id"],
            "--attempt-id", branch["attempt_id"], "--claim-token", branch["claim_token"],
            "--result-manifest", str(path), "--op-id", f"mapper-result-{self.counter}",
        )

    def _awaiting_design_fanout(self, tags=None):
        selected = tags or ["security_privacy"]
        self.initialize(tags=selected)
        self._record_mapper(self.claim(), tags=selected)
        self.success(self.claim())
        self.advance("design_inputs")
        return next(
            fanout for fanout in self.graphctl("status", "--run-id", "RUN-1")["fanouts"]
            if fanout["stage"] == "design"
        )

    def _sealed_research(self):
        self.initialize(legacy_research=True)
        mapper = self.claim_raw()
        self._record_mapper(mapper)
        research = next(
            fanout for fanout in self.graphctl("status", "--run-id", "RUN-1")["fanouts"]
            if fanout["stage"] == "research"
        )
        self.assess_fanout(research["fanout_id"])
        self.success(self.claim_raw())
        self.success(self.claim_raw())
        sealed = self.advance("research_collection")
        return sealed, next(
            branch for branch in self.graphctl("status", "--run-id", "RUN-1")["branches"]
            if branch["node_key"] == "tech_lead"
        )

    def _resource_assessment(self, fanout, dependencies=None, claims=None):
        evidence = self.repo_artifact("finding", "fanout-resource-proof-" + str(self.counter))
        members = []
        for index, branch_id in enumerate(reversed(fanout["member_branch_ids"])):
            default = {
                "writable_paths": [
                    {"path": "src/member-{}/file.py".format(index), "scope": "exact"},
                    {"path": "docs/member-{}".format(index), "scope": "subtree"},
                ],
                "mutable_state_refs": ["state:member-{}".format(index)],
                "exclusive_device_refs": ["device:member-{}".format(index)],
                "services": [{"ref": "service:review", "units": 1, "capacity": len(fanout["member_branch_ids"])}],
            }
            members.append({
                "branch_id": branch_id,
                "resources": (claims or {}).get(branch_id, default),
            })
        return {
            "schema_version": 1, "kind": "fanout_assessment", "run_id": "RUN-1",
            "fanout_id": fanout["fanout_id"], "members": members,
            "dependencies": dependencies or [], "evidence": [evidence],
        }

    def _record_assessment_manifest(self, fanout, manifest, op_id):
        path = self.inbox_manifest(manifest)
        return self.graphctl(
            "record", "fanout-assessment", "--run-id", "RUN-1", "--fanout-id", fanout["fanout_id"],
            "--assessment-manifest", str(path), "--authority-ref", "authority:test", "--op-id", op_id,
        )

    def _assert_failed_assessment_atomic(self, fanout, manifest, code, op_id):
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        with self.store.connect(database) as connection:
            before_revision = connection.execute("SELECT state_revision FROM runs").fetchone()[0]
            before_envelopes = connection.execute(
                "SELECT branch_id,envelope_json,status FROM nodes ORDER BY branch_id"
            ).fetchall()
            before_artifacts = connection.execute(
                "SELECT COUNT(*) FROM artifacts WHERE ref LIKE ?", ("ledger:" + fanout["fanout_id"] + "#%",)
            ).fetchone()[0]
        with self.assertRaisesRegex((StateError, ContractError), code):
            self._record_assessment_manifest(fanout, manifest, op_id)
        with self.store.connect(database) as connection:
            row = connection.execute("SELECT * FROM fanouts WHERE fanout_id=?", (fanout["fanout_id"],)).fetchone()
            self.assertEqual(row["status"], "awaiting")
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM fanout_dependencies WHERE fanout_id=?", (fanout["fanout_id"],)
            ).fetchone()[0], 0)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM artifacts WHERE ref LIKE ?", ("ledger:" + fanout["fanout_id"] + "#%",)
            ).fetchone()[0], before_artifacts)
            self.assertEqual(connection.execute("SELECT state_revision FROM runs").fetchone()[0], before_revision)
            after_envelopes = connection.execute(
                "SELECT branch_id,envelope_json,status FROM nodes ORDER BY branch_id"
            ).fetchall()
            self.assertEqual([tuple(row) for row in after_envelopes], [tuple(row) for row in before_envelopes])
            self.assertIsNone(connection.execute(
                "SELECT 1 FROM operations WHERE operation_id=?", (op_id,)
            ).fetchone())

    def _assert_corrupt_mutation_rejected(self, code, op_id):
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        with self.store.connect(database) as connection:
            revision = connection.execute("SELECT state_revision FROM runs").fetchone()[0]
        with self.assertRaisesRegex(StateError, code):
            self.graphctl("next", "--run-id", "RUN-1", "--claim", "--op-id", op_id)
        with self.store.connect(database) as connection:
            self.assertEqual(connection.execute("SELECT state_revision FROM runs").fetchone()[0], revision)
            self.assertIsNone(connection.execute(
                "SELECT 1 FROM operations WHERE operation_id=?", (op_id,)
            ).fetchone())

    def test_late_result_from_previous_attempt_is_fenced(self):
        self.initialize()
        first = self.claim()
        timeout_manifest = self.control_manifest("timeout", "WORKER_TIMEOUT", {"branch_id": first["branch_id"]})
        timeout_value = json.loads(timeout_manifest.read_text(encoding="utf-8"))
        timeout_value.update({
            "attempt_id": first["attempt_id"],
            "claim_digest": sha256_bytes(first["claim_token"].encode("utf-8")),
        })
        timeout_manifest.write_text(json.dumps(timeout_value), encoding="utf-8")
        self.graphctl(
            "record", "timeout", "--run-id", "RUN-1", "--branch-id", first["branch_id"],
            "--attempt-id", first["attempt_id"], "--claim-token", first["claim_token"],
            "--reason-code", "WORKER_TIMEOUT", "--evidence-manifest", str(timeout_manifest),
            "--op-id", "timeout-1",
        )
        self.graphctl("record", "retry", "--run-id", "RUN-1", "--branch-id", first["branch_id"], "--reason-code", "RETRY", "--op-id", "retry-1")
        second = self.claim()
        stale = {
            "schema_version": 1, "task_id": "TASK-1", "route_label": "full_delivery",
            "impact_tags": [], "evidence_refs": [], "attempt_id": first["attempt_id"],
            "claim_digest": sha256_bytes(first["claim_token"].encode("utf-8")),
        }
        path = self.inbox_manifest(stale)
        with self.assertRaisesRegex(StateError, "ATTEMPT_FENCE_MISMATCH"):
            self.graphctl(
                "record", "branch-result", "--run-id", "RUN-1", "--branch-id", second["branch_id"],
                "--attempt-id", first["attempt_id"], "--claim-token", first["claim_token"],
                "--result-manifest", str(path), "--op-id", "stale-result-1",
            )

    def test_heartbeat_and_expired_lease_are_visible(self):
        self.initialize()
        branch = self.claim()
        heartbeat = self.graphctl(
            "record", "heartbeat", "--run-id", "RUN-1", "--branch-id", branch["branch_id"],
            "--attempt-id", branch["attempt_id"], "--claim-token", branch["claim_token"], "--op-id", "heartbeat-1",
        )
        self.assertEqual(heartbeat["code"], "HEARTBEAT_RECORDED")
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        with self.store.connect(database) as connection:
            envelope = json.loads(connection.execute("SELECT envelope_json FROM nodes WHERE branch_id=?", (branch["branch_id"],)).fetchone()[0])
            envelope["lease_expires_at"] = "2000-01-01T00:00:00Z"
            connection.execute("UPDATE nodes SET envelope_json=? WHERE branch_id=?", (json.dumps(envelope), branch["branch_id"]))
            connection.commit()
        status = self.graphctl("status", "--run-id", "RUN-1")
        self.assertEqual(status["next_action"]["kind"], "timeout_expired")

    def test_only_local_check_runner_receipts_can_satisfy_checks(self):
        self.initialize()
        self._record_mapper(self.claim())
        receipt = self.graphctl("check", "run", "--run-id", "RUN-1", "--check-id", "repo-check", "--op-id", "check-1")
        self.assertEqual(receipt["code"], "CHECK_RECORDED")
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        with self.store.connect(database) as connection:
            row = connection.execute("SELECT * FROM check_evidence WHERE check_id='repo-check'").fetchone()
            artifact = connection.execute("SELECT * FROM artifacts WHERE ref=?", (row["artifact_ref"],)).fetchone()
            self.assertEqual(artifact["source_type"], "ledger")
            self.assertEqual(json.loads(artifact["content_json"])["kind"], "check_receipt")
        forged = self.repo_artifact("check_evidence", "forged-check")
        with self.assertRaisesRegex(StateError, "CHECK_RECEIPT_REQUIRED"):
            self.graphctl(
                "record", "check-evidence", "--run-id", "RUN-1", "--check-id", "repo-check",
                "--outcome", "PASS", "--artifact-ref", forged["ref"], "--artifact-sha256", forged["sha256"],
                "--op-id", "forged-check-1",
            )

    def test_successful_non_mapper_result_keeps_attempt_provenance(self):
        self.initialize()
        self._record_mapper(self.claim())
        branch = self.claim()
        artifact = self.repo_artifact(branch["output_contract"]["artifact_kind"], "technical-design")
        manifest = {
            "schema_version": 1, "run_id": "RUN-1", "branch_id": branch["branch_id"],
            "status": "succeeded", "output_kind": branch["output_contract"]["artifact_kind"],
            "artifact_ref": artifact, "evidence": [], "findings": [],
            "attempt_id": branch["attempt_id"],
            "claim_digest": sha256_bytes(branch["claim_token"].encode("utf-8")),
        }
        self.counter += 1
        path = self.inbox_manifest(manifest)
        result = self.graphctl(
            "record", "branch-result", "--run-id", "RUN-1", "--branch-id", branch["branch_id"],
            "--attempt-id", branch["attempt_id"], "--claim-token", branch["claim_token"],
            "--result-manifest", str(path), "--op-id", f"design-result-{self.counter}",
        )
        self.assertEqual(result["branch_status"], "succeeded")
        self.assertEqual(self.graphctl("status", "--run-id", "RUN-1")["status"], "active")

    def test_execution_plan_is_visible_and_blocks_claim_until_human_approval(self):
        initialized = self.initialize(size="small", approve=False)
        plan = initialized["execution_plan"]
        self.assertEqual(plan["size"], "small")
        self.assertTrue(plan["approval_required"])
        senior = next(item for item in plan["assignments"] if item["node_key"] == "senior_engineer")
        self.assertEqual((senior["model"], senior["reasoning_effort"]), ("gpt-6.2-sol", "xhigh"))
        ready = self.graphctl("next", "--run-id", "RUN-1")
        self.assertEqual(ready["code"], "EXECUTION_PLAN_APPROVAL_REQUIRED")
        with self.assertRaisesRegex(StateError, "EXECUTION_PLAN_APPROVAL_REQUIRED"):
            self.claim()
        self.graphctl(
            "record", "plan-approval", "--run-id", "RUN-1",
            "--plan-digest", initialized["execution_plan_digest"], "--decision", "APPROVE",
            "--authority-ref", "authority:test", "--op-id", "plan-approval-1",
        )
        branch = self.claim()
        self.assertEqual((branch["model"], branch["reasoning_effort"]), (MUSE_MODEL, "xhigh"))

    def test_rejected_execution_plan_blocks_the_run(self):
        initialized = self.initialize(approve=False)
        result = self.graphctl(
            "record", "plan-approval", "--run-id", "RUN-1",
            "--plan-digest", initialized["execution_plan_digest"], "--decision", "REJECT",
            "--authority-ref", "authority:test", "--op-id", "plan-rejection-1",
        )
        self.assertEqual(result["status"], "blocked")
        status = self.graphctl("status", "--run-id", "RUN-1")
        self.assertEqual(status["execution_plan"]["status"], "rejected")
        with self.assertRaisesRegex(StateError, "GRAPH_BLOCKED"):
            self.claim()

    def test_critical_delivery_is_forced_through_security_full_delivery(self):
        policy, snapshot = load_policy(self.repo)
        task = self.task(route="fast_path")
        task["risk_level"] = "critical"
        with self.assertRaisesRegex(ContractError, "CRITICAL_REQUIRES_FULL_DELIVERY"):
            validate_task_brief(task, snapshot.digest, policy)
        task["minimum_route"] = "full_delivery"
        with self.assertRaisesRegex(ContractError, "CRITICAL_REQUIRES_SECURITY_REVIEW"):
            validate_task_brief(task, snapshot.digest, policy)
        task["mandatory_impact_tags"] = ["security_privacy"]
        validate_task_brief(task, snapshot.digest, policy)

    def test_approval_records_local_actor_attestation(self):
        task = self.task()
        task["required_human_decisions"] = ["human-1"]
        self.initialize_task(task)
        self._record_mapper(self.claim())
        scope = self.repo_artifact("acceptance_evidence", "approval-scope")
        self.graphctl(
            "record", "acceptance-evidence", "--run-id", "RUN-1", "--criterion-id", "AC-001",
            "--artifact-ref", scope["ref"], "--artifact-sha256", scope["sha256"], "--op-id", "acceptance-1",
        )
        self.graphctl(
            "record", "approval", "--run-id", "RUN-1", "--approval-id", "human-1",
            "--scope-ref", scope["ref"], "--decision", "APPROVE", "--authority-ref", "authority:test",
            "--artifact-sha256", scope["sha256"], "--op-id", "approval-1",
        )
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        with self.store.connect(database) as connection:
            self.assertIsNotNone(connection.execute("SELECT 1 FROM approval_attestations WHERE approval_id='human-1'").fetchone())
            connection.execute("DELETE FROM approval_attestations WHERE approval_id='human-1'")
            connection.commit()
        with self.assertRaisesRegex(StateError, "APPROVAL_ATTESTATION_INVALID"):
            self.graphctl("status", "--run-id", "RUN-1")

    def test_whole_join_deletion_is_detected_from_operation_history(self):
        self.initialize(tags=["security_privacy"])
        self._record_mapper(self.claim(), tags=["security_privacy"])
        self.success(self.claim())
        join = self.open_join("design_inputs")
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        with self.store.connect(database) as connection:
            connection.execute("DELETE FROM join_members WHERE join_id=?", (join["join_id"],))
            connection.execute("DELETE FROM joins WHERE join_id=?", (join["join_id"],))
            connection.commit()
        self._assert_corrupt_mutation_rejected("TOPOLOGY_JOIN_INVALID", "deleted-join-claim")

    def test_whole_successor_deletion_is_detected_from_operation_history(self):
        self.initialize(legacy_research=True)
        self._record_mapper(self.claim())
        branches = self.graphctl("status", "--run-id", "RUN-1")["branches"]
        successor_id = next(
            item["branch_id"] for item in branches
            if item["node_key"] == "design_research_architecture"
        )
        with self.store.connect(self.store.db_path("albanian-live-translate", "RUN-1")) as connection:
            # Research branches are persisted as collection members immediately,
            # so disable SQLite FK enforcement only for this corruption probe.
            connection.execute("PRAGMA foreign_keys=OFF")
            connection.execute("DELETE FROM nodes WHERE branch_id=?", (successor_id,))
            connection.commit()
        self._assert_corrupt_mutation_rejected(
            "TOPOLOGY_NODE_INVALID|JOIN_MEMBERSHIP_INVALID", "deleted-successor-claim"
        )

    def test_inline_mapper_witness_requires_the_exact_successor(self):
        self.initialize()
        mapper = self.claim_raw()
        self._record_mapper(mapper)
        resumed = self.graphctl("resume", "--run-id", "RUN-1", "--ack-degraded-permissions", "--ack-degraded-durability")
        self.assertEqual(resumed["next_action"]["kind"], "claim")
        self.assertEqual(resumed["joins"], [])
        lead = self.claim_raw()
        self.assertEqual((lead["node_key"], lead["generation"]), ("tech_lead", 0))
        self.assertTrue(any(item["ref"].startswith(f"ledger:{mapper['branch_id']}#sha256=") for item in lead["inputs"]))
        design = next(item for item in lead["inputs"] if item.get("content", {}).get("kind") == "design_evidence")
        self.assertEqual(design["content"]["route_label"], "full_delivery")
        self.assertEqual(design["content"]["impact_tags"], [])
        self.assertTrue(design["content"]["evidence_refs"][0].startswith("repo:docs/artifacts/impact-evidence.json#sha256="))
        self.assertNotIn("claim_digest", design["content"])
        self.assertEqual(sha256_bytes(canonical_bytes(design["content"])), design["sha256"])
        with self.store.connect(self.store.db_path("albanian-live-translate", "RUN-1")) as connection:
            row = connection.execute("SELECT operation_id,response_json FROM operations WHERE resulting_revision=4").fetchone()
            response = json.loads(row["response_json"])
            self.assertEqual(response["successor_branch_ids"], [lead["branch_id"]])
            response["successor_branch_ids"] = []
            connection.execute("UPDATE operations SET response_json=? WHERE operation_id=?",
                               (json.dumps(response, sort_keys=True), row["operation_id"]))
            connection.commit()
        self._assert_corrupt_mutation_rejected("TOPOLOGY_HISTORY_INVALID", "missing-inline-successor")

    def test_initialized_plan_cannot_switch_design_workflow(self):
        self.initialize(approve=False)
        with self.store.connect(self.store.db_path("albanian-live-translate", "RUN-1")) as connection:
            task = json.loads(connection.execute("SELECT task_json FROM runs").fetchone()[0])
            plan = json.loads(connection.execute("SELECT plan_json FROM execution_plans").fetchone()[0])
            del plan["design_workflow_version"]
            legacy = reconstruct_execution_plan("RUN-1", task, plan)
            connection.execute("UPDATE execution_plans SET plan_json=?,plan_digest=?",
                               (json.dumps(legacy, sort_keys=True), legacy["plan_digest"]))
            connection.commit()
        with self.assertRaisesRegex(StateError, "EXECUTION_PLAN_STATE_INVALID"):
            self.graphctl("status", "--run-id", "RUN-1")

    def test_direct_design_cannot_resume_without_its_run_task(self):
        self.initialize()
        recorded = self._record_mapper(self.claim_raw())
        lead = recorded["successor_branch_ids"][0]
        with self.store.connect(self.store.db_path("albanian-live-translate", "RUN-1")) as connection:
            row = connection.execute("SELECT envelope_json FROM nodes WHERE branch_id=?", (lead,)).fetchone()
            envelope = json.loads(row["envelope_json"])
            envelope["inputs"] = [item for item in envelope["inputs"] if item["kind"] != "task_brief"]
            connection.execute("UPDATE nodes SET envelope_json=? WHERE branch_id=?", (json.dumps(envelope), lead))
            connection.commit()
        with self.assertRaisesRegex(StateError, "TOPOLOGY_EDGE_INVALID"):
            self.graphctl("resume", "--run-id", "RUN-1", "--ack-degraded-permissions", "--ack-degraded-durability")

    def test_design_workflow_uses_the_exact_revision_one_receipt(self):
        self.initialize(approve=False)
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        with self.store.connect(database) as connection:
            original = connection.execute("SELECT response_json FROM operations WHERE resulting_revision=1").fetchone()[0]
        for case in ("relabeled", "missing", "null", "boolean", "float", "wrong", "malformed"):
            with self.subTest(case=case):
                response = json.loads(original)
                if case == "relabeled":
                    response["code"] = "BRANCH_RESULT_RECORDED"
                elif case == "malformed":
                    response["execution_plan"] = []
                elif case == "missing":
                    del response["execution_plan"]["design_workflow_version"]
                else:
                    response["execution_plan"]["design_workflow_version"] = {
                        "null": None, "boolean": True, "float": 1.0, "wrong": 2,
                    }[case]
                with self.store.connect(database) as connection:
                    connection.execute("UPDATE operations SET response_json=? WHERE resulting_revision=1", (json.dumps(response),))
                    connection.commit()
                with self.assertRaisesRegex(StateError, "EXECUTION_PLAN_STATE_INVALID"):
                    self.graphctl("status", "--run-id", "RUN-1")

    def test_exact_legacy_initialization_retry_replays_original_plan(self):
        initialized = self.initialize(host="claude", size="small", approve=False, legacy_research=True)
        args = (
            "--ack-degraded-permissions", "--ack-degraded-durability", "init", "--run-id", "RUN-1",
            "--task-brief", str(self.repo / "docs" / "task.json"), "--op-id", "init-1", "--host", "claude",
        )
        replay = self.graphctl(*args, "--size", "small")
        self.assertEqual(replay, {**initialized, "code": "REPLAYED"})
        with self.assertRaisesRegex(StateError, "OPERATION_CONFLICT"):
            self.graphctl(*args, "--size", "medium")
        with self.assertRaisesRegex(StateError, "OPERATION_CONFLICT"):
            self.graphctl(*args[:-1], "codex", "--size", "small")
        task_path = self.repo / "docs" / "task.json"
        task_path.write_bytes(task_path.read_bytes() + b" ")
        with self.assertRaisesRegex(StateError, "OPERATION_CONFLICT"):
            self.graphctl(*args, "--size", "small")

    def test_exact_legacy_init_replays_when_approval_commits_between_reads(self):
        initialized = self.initialize(host="claude", approve=False, legacy_research=True)
        digest = initialized["execution_plan_digest"]
        validate_plan = cli_module._validate_execution_plan

        def approve_before_plan_read(connection, run, task):
            self.assertEqual(run["status"], "initialized")
            approval = self.graphctl(
                "record", "plan-approval", "--run-id", "RUN-1", "--plan-digest", digest,
                "--decision", "APPROVE", "--authority-ref", "authority:test", "--op-id", "racing-approval",
            )
            self.assertEqual(approval["code"], "EXECUTION_PLAN_APPROVED")
            return validate_plan(connection, run, task)

        with patch.object(cli_module, "_validate_execution_plan", side_effect=approve_before_plan_read) as validate:
            replay = self.graphctl(
                "--ack-degraded-permissions", "--ack-degraded-durability", "init", "--run-id", "RUN-1",
                "--task-brief", str(self.repo / "docs" / "task.json"), "--op-id", "init-1", "--host", "claude",
            )
            validate.assert_called_once()
        self.assertEqual(replay, {**initialized, "code": "REPLAYED"})
        status = self.graphctl("status", "--run-id", "RUN-1")
        self.assertEqual(status["execution_plan"]["status"], "approved")
        self.assertEqual(status["execution_plan"]["plan_digest"], digest)
        self.assertEqual(status["state_revision"], 2)

    def test_research_collection_witness_requires_exact_tech_lead_successor(self):
        sealed, tech_lead = self._sealed_research()
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        with self.store.connect(database) as connection:
            rows = connection.execute("SELECT operation_id,response_json FROM operations").fetchall()
            witness = next(
                row for row in rows
                if json.loads(row["response_json"]).get("join_id") == sealed["join_id"]
            )
            response = json.loads(witness["response_json"])
            response["successor_branch_ids"] = []
            connection.execute(
                "UPDATE operations SET response_json=? WHERE operation_id=?",
                (json.dumps(response, sort_keys=True), witness["operation_id"]),
            )
            connection.commit()
        self._assert_corrupt_mutation_rejected("TOPOLOGY_HISTORY_INVALID", "missing-research-successor")

    def test_research_tech_lead_successor_cannot_appear_on_unrelated_operation(self):
        sealed, tech_lead = self._sealed_research()
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        with self.store.connect(database) as connection:
            rows = connection.execute("SELECT operation_id,response_json FROM operations").fetchall()
            unrelated = next(
                row for row in rows
                if json.loads(row["response_json"]).get("code") == "BRANCH_RESULT_RECORDED"
                and json.loads(row["response_json"]).get("branch_id")
            )
            response = json.loads(unrelated["response_json"])
            response["successor_branch_ids"].append(tech_lead["branch_id"])
            connection.execute(
                "UPDATE operations SET response_json=? WHERE operation_id=?",
                (json.dumps(response, sort_keys=True), unrelated["operation_id"]),
            )
            connection.commit()
        self._assert_corrupt_mutation_rejected("TOPOLOGY_HISTORY_INVALID", "unrelated-research-successor")

    def test_extra_node_and_join_fail_before_mutation(self):
        self.initialize()
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        with self.store.connect(database) as connection:
            source = connection.execute("SELECT * FROM nodes WHERE node_key='impact_mapper'").fetchone()
            envelope = json.loads(source["envelope_json"])
            envelope.update({"branch_id": "extra-branch", "node_instance_id": "extra-node", "generation": 1})
            connection.execute(
                """INSERT INTO nodes(branch_id,run_id,node_instance_id,node_key,role,stage,generation,
                mandatory,specialist_tag,status,retry_count,max_retries,envelope_json)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                ("extra-branch", "RUN-1", "extra-node", source["node_key"], source["role"],
                 source["stage"], 1, source["mandatory"], None, "ready", 0,
                 source["max_retries"], json.dumps(envelope)),
            )
            connection.commit()
        self._assert_corrupt_mutation_rejected("STABLE_ID_INVALID|TOPOLOGY_NODE_INVALID", "extra-node-claim")

        self.tearDown(); self.setUp()
        self.initialize(); self._record_mapper(self.claim()); self.success(self.claim())
        with self.store.connect(self.store.db_path("albanian-live-translate", "RUN-1")) as connection:
            tech = connection.execute("SELECT * FROM nodes WHERE node_key='tech_lead'").fetchone()
            connection.execute(
                "INSERT INTO joins(join_id,run_id,join_key,kind,stage,generation,status,degraded) VALUES(?,?,?,?,?,?,?,0)",
                ("extra-join", "RUN-1", "closure", "closure", "closure", 99, "open"),
            )
            connection.execute("INSERT INTO join_members VALUES(?,?,1)", ("extra-join", tech["branch_id"]))
            connection.commit()
        self._assert_corrupt_mutation_rejected("STABLE_ID_INVALID|JOIN_MEMBERSHIP_INVALID", "extra-join-claim")

    def test_removed_and_added_join_member_edges_fail_closed(self):
        fanout = self._awaiting_design_fanout(["audio_realtime_translation", "security_privacy"])
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        with self.store.connect(database) as connection:
            collection = connection.execute("SELECT * FROM joins WHERE join_key='design_collection'").fetchone()
            connection.execute(
                "DELETE FROM join_members WHERE join_id=? AND branch_id=?",
                (collection["join_id"], fanout["member_branch_ids"][0]),
            )
            connection.commit()
        self._assert_corrupt_mutation_rejected("JOIN_MEMBERSHIP_INVALID", "removed-member-claim")

        self.tearDown(); self.setUp()
        self._awaiting_design_fanout(["audio_realtime_translation", "security_privacy"])
        with self.store.connect(self.store.db_path("albanian-live-translate", "RUN-1")) as connection:
            collection = connection.execute("SELECT * FROM joins WHERE join_key='design_collection'").fetchone()
            producer = connection.execute("SELECT * FROM nodes WHERE node_key='tech_lead'").fetchone()
            connection.execute(
                "INSERT INTO join_members VALUES(?,?,1)", (collection["join_id"], producer["branch_id"])
            )
            connection.commit()
        self._assert_corrupt_mutation_rejected("JOIN_MEMBERSHIP_INVALID", "added-member-claim")

    def test_assessment_envelope_and_dependency_mismatches_fail_closed(self):
        fanout = self._awaiting_design_fanout()
        self._record_assessment_manifest(fanout, self._resource_assessment(fanout), "envelope-assessment")
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        with self.store.connect(database) as connection:
            assessed = connection.execute("SELECT * FROM fanouts WHERE fanout_id=?", (fanout["fanout_id"],)).fetchone()
            branch_id = fanout["member_branch_ids"][0]
            envelope = json.loads(connection.execute(
                "SELECT envelope_json FROM nodes WHERE branch_id=?", (branch_id,)
            ).fetchone()[0])
            envelope["inputs"] = [item for item in envelope["inputs"] if item["ref"] != assessed["assessment_ref"]]
            connection.execute("UPDATE nodes SET envelope_json=? WHERE branch_id=?", (json.dumps(envelope), branch_id))
            connection.commit()
        self._assert_corrupt_mutation_rejected("FANOUT_ASSESSMENT_INVALID", "envelope-mismatch-claim")

        self.tearDown(); self.setUp()
        fanout = self._awaiting_design_fanout()
        self._record_assessment_manifest(fanout, self._resource_assessment(fanout), "provenance-assessment")
        with self.store.connect(self.store.db_path("albanian-live-translate", "RUN-1")) as connection:
            connection.execute("DROP TRIGGER fanout_transition_guard")
            connection.execute(
                "UPDATE fanouts SET actor='tampered-actor' WHERE fanout_id=?", (fanout["fanout_id"],)
            )
            connection.commit()
        self._assert_corrupt_mutation_rejected(
            "FANOUT_ASSESSMENT_INVALID", "provenance-mismatch-claim"
        )

        self.tearDown(); self.setUp()
        fanout = self._awaiting_design_fanout()
        before, after = fanout["member_branch_ids"]
        dependencies = [{"before_branch_id": before, "after_branch_id": after, "reason": "ordered"}]
        self._record_assessment_manifest(
            fanout, self._resource_assessment(fanout, dependencies=dependencies), "dependency-assessment"
        )
        with self.store.connect(self.store.db_path("albanian-live-translate", "RUN-1")) as connection:
            connection.execute("DROP TRIGGER fanout_dependency_delete_guard")
            connection.execute(
                "DELETE FROM fanout_dependencies WHERE fanout_id=?", (fanout["fanout_id"],)
            )
            connection.commit()
        self._assert_corrupt_mutation_rejected(
            "FANOUT_DEPENDENCY_STATE_INVALID", "dependency-mismatch-claim"
        )

    def test_fanout_assessment_gates_claim_and_orders_promotion(self):
        self.initialize(tags=["security_privacy"])
        self._record_mapper(self.claim(), tags=["security_privacy"])
        self.success(self.claim())
        self.advance("design_inputs")
        required = self.graphctl("next", "--run-id", "RUN-1")
        self.assertEqual(required["code"], "FANOUT_ASSESSMENT_REQUIRED")
        fanout = next(
            item for item in self.graphctl("status", "--run-id", "RUN-1")["fanouts"]
            if item["stage"] == "design"
        )
        before, after = fanout["member_branch_ids"]
        result = self.assess_fanout(fanout["fanout_id"], [{
            "before_branch_id": before, "after_branch_id": after, "reason": "shared review state",
        }])
        self.assertEqual(result["ready_branch_ids"], [before])
        by_id = {item["branch_id"]: item for item in self.graphctl("status", "--run-id", "RUN-1")["branches"]}
        self.assertEqual((by_id[before]["status"], by_id[after]["status"]), ("ready", "pending"))
        first = self.claim()
        timeout_path = self.control_manifest("timeout", "WORKER_TIMEOUT", first)
        timeout = json.loads(timeout_path.read_text(encoding="utf-8"))
        timeout.update({
            "attempt_id": first["attempt_id"],
            "claim_digest": sha256_bytes(first["claim_token"].encode("utf-8")),
        })
        timeout_path.write_text(json.dumps(timeout), encoding="utf-8")
        self.graphctl(
            "record", "timeout", "--run-id", "RUN-1", "--branch-id", before,
            "--attempt-id", first["attempt_id"], "--claim-token", first["claim_token"],
            "--reason-code", "WORKER_TIMEOUT", "--evidence-manifest", str(timeout_path),
            "--op-id", "ordered-timeout",
        )
        by_id = {item["branch_id"]: item for item in self.graphctl("status", "--run-id", "RUN-1")["branches"]}
        self.assertEqual(by_id[after]["status"], "pending")
        self.graphctl(
            "record", "retry", "--run-id", "RUN-1", "--branch-id", before,
            "--reason-code", "RETRY", "--op-id", "ordered-retry",
        )
        self.success(self.claim())
        by_id = {item["branch_id"]: item for item in self.graphctl("status", "--run-id", "RUN-1")["branches"]}
        self.assertEqual(by_id[after]["status"], "ready")

    def test_fanout_assessment_is_atomic_replayable_and_single_assignment(self):
        self.initialize(tags=["security_privacy"])
        self._record_mapper(self.claim(), tags=["security_privacy"])
        self.success(self.claim())
        self.advance("design_inputs")
        fanout = next(
            item for item in self.graphctl("status", "--run-id", "RUN-1")["fanouts"]
            if item["stage"] == "design"
        )
        evidence = self.repo_artifact("finding", "assessment-proof")

        def manifest(member_ids):
            return {
                "schema_version": 1, "kind": "fanout_assessment", "run_id": "RUN-1",
                "fanout_id": fanout["fanout_id"],
                "members": [{
                    "branch_id": branch_id,
                    "resources": {
                        "writable_paths": [], "mutable_state_refs": [],
                        "exclusive_device_refs": [], "services": [],
                    },
                } for branch_id in member_ids],
                "dependencies": [], "evidence": [evidence],
            }

        invalid_path = self.inbox_manifest(manifest(fanout["member_branch_ids"][:-1]))
        with self.assertRaisesRegex(ContractError, "FANOUT_MEMBER_INVALID"):
            self.graphctl(
                "record", "fanout-assessment", "--run-id", "RUN-1",
                "--fanout-id", fanout["fanout_id"], "--assessment-manifest", str(invalid_path),
                "--authority-ref", "authority:test", "--op-id", "assessment-invalid",
            )
        self.assertEqual(
            next(item for item in self.graphctl("status", "--run-id", "RUN-1")["fanouts"]
                 if item["fanout_id"] == fanout["fanout_id"])["status"],
            "awaiting",
        )

        valid_path = self.inbox_manifest(manifest(fanout["member_branch_ids"]))
        args = (
            "record", "fanout-assessment", "--run-id", "RUN-1", "--fanout-id", fanout["fanout_id"],
            "--assessment-manifest", str(valid_path), "--authority-ref", "authority:test",
            "--op-id", "assessment-valid",
        )
        recorded = self.graphctl(*args)
        replay = self.graphctl(*args)
        self.assertEqual((recorded["code"], replay["code"]), ("FANOUT_ASSESSMENT_RECORDED", "REPLAYED"))
        with self.assertRaisesRegex(StateError, "FANOUT_ASSESSMENT_EXISTS"):
            self.graphctl(
                "record", "fanout-assessment", "--run-id", "RUN-1",
                "--fanout-id", fanout["fanout_id"], "--assessment-manifest", str(valid_path),
                "--authority-ref", "authority:test", "--op-id", "assessment-replacement",
            )

    def test_retained_schemas_fail_closed_without_mutation(self):
        self.initialize()
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        for schema_version in (2, 3, 4):
            with self.subTest(schema_version=schema_version):
                with self.store.connect(database) as connection:
                    connection.execute("UPDATE runs SET state_schema_version=?", (schema_version,))
                    connection.commit()
                    revision = connection.execute("SELECT state_revision FROM runs").fetchone()[0]
                    operation_count = connection.execute("SELECT COUNT(*) FROM operations").fetchone()[0]
                with self.assertRaisesRegex(StateError, "UNSUPPORTED_STATE_SCHEMA"):
                    self.graphctl(
                        "next", "--run-id", "RUN-1", "--claim",
                        "--op-id", "unsupported-schema-{}".format(schema_version),
                    )
                with self.store.connect(database) as connection:
                    current = connection.execute(
                        "SELECT state_schema_version,state_revision FROM runs"
                    ).fetchone()
                    self.assertEqual(tuple(current), (schema_version, revision))
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM operations").fetchone()[0], operation_count)

    def test_real_resource_assessment_is_canonical_and_promotes_three_roots(self):
        fanout = self._awaiting_design_fanout(["audio_realtime_translation", "security_privacy"])
        self.assertEqual(len(fanout["member_branch_ids"]), 3)
        result = self._record_assessment_manifest(
            fanout, self._resource_assessment(fanout), "real-resource-assessment"
        )
        self.assertEqual(result["ready_branch_ids"], fanout["member_branch_ids"])
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        with self.store.connect(database) as connection:
            persisted = connection.execute(
                "SELECT * FROM fanouts WHERE fanout_id=?", (fanout["fanout_id"],)
            ).fetchone()
            artifact = connection.execute(
                "SELECT * FROM artifacts WHERE ref=?", (persisted["assessment_ref"],)
            ).fetchone()
            content = json.loads(artifact["content_json"])
            self.assertEqual(
                [member["branch_id"] for member in content["members"]],
                sorted(fanout["member_branch_ids"]),
            )
            self.assertTrue(all(
                member["resources"][category]
                for member in content["members"]
                for category in ("writable_paths", "mutable_state_refs", "exclusive_device_refs", "services")
            ))
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM nodes WHERE status='ready' AND branch_id IN ({})".format(
                    ",".join("?" for _ in fanout["member_branch_ids"])
                ), fanout["member_branch_ids"],
            ).fetchone()[0], 3)
            assessment_ref = persisted["assessment_ref"]
            for branch_id in fanout["member_branch_ids"]:
                envelope = json.loads(connection.execute(
                    "SELECT envelope_json FROM nodes WHERE branch_id=?", (branch_id,)
                ).fetchone()[0])
                self.assertEqual(sum(item["ref"] == assessment_ref for item in envelope["inputs"]), 1)

    def test_invalid_resource_assessments_are_atomic(self):
        fanout = self._awaiting_design_fanout(["audio_realtime_translation", "security_privacy"])
        member_ids = fanout["member_branch_ids"]

        def unique_claims():
            return {
                branch_id: {
                    "writable_paths": [{"path": "src/{}.py".format(index), "scope": "exact"}],
                    "mutable_state_refs": ["state:{}".format(index)],
                    "exclusive_device_refs": ["device:{}".format(index)],
                    "services": [{"ref": "service:review", "units": 1, "capacity": 3}],
                }
                for index, branch_id in enumerate(member_ids)
            }

        for category in ("file", "state", "device"):
            claims = unique_claims()
            if category == "file":
                claims[member_ids[0]]["writable_paths"] = [{"path": "src/shared", "scope": "subtree"}]
                claims[member_ids[1]]["writable_paths"] = [{"path": "src/shared/file.py", "scope": "exact"}]
            elif category == "state":
                claims[member_ids[0]]["mutable_state_refs"] = ["state:shared"]
                claims[member_ids[1]]["mutable_state_refs"] = ["state:shared"]
            else:
                claims[member_ids[0]]["exclusive_device_refs"] = ["device:shared"]
                claims[member_ids[1]]["exclusive_device_refs"] = ["device:shared"]
            self._assert_failed_assessment_atomic(
                fanout, self._resource_assessment(fanout, claims=claims),
                "FANOUT_UNORDERED_CONFLICT", "unordered-" + category,
            )

        inconsistent = unique_claims()
        inconsistent[member_ids[0]]["services"][0]["capacity"] = 2
        self._assert_failed_assessment_atomic(
            fanout, self._resource_assessment(fanout, claims=inconsistent),
            "FANOUT_CAPACITY_INVALID", "inconsistent-capacity",
        )
        over_capacity = unique_claims()
        for resources in over_capacity.values():
            resources["services"][0]["capacity"] = 2
        self._assert_failed_assessment_atomic(
            fanout, self._resource_assessment(fanout, claims=over_capacity),
            "FANOUT_CAPACITY_EXCEEDED", "over-capacity",
        )
        cycle = [
            {"before_branch_id": member_ids[0], "after_branch_id": member_ids[1], "reason": "first"},
            {"before_branch_id": member_ids[1], "after_branch_id": member_ids[0], "reason": "cycle"},
        ]
        self._assert_failed_assessment_atomic(
            fanout, self._resource_assessment(fanout, dependencies=cycle),
            "FANOUT_CYCLE", "cycle-assessment",
        )

    def test_mandatory_ready_branch_cannot_be_skipped(self):
        fanout = self._awaiting_design_fanout()
        self._record_assessment_manifest(fanout, self._resource_assessment(fanout), "skip-assessment")
        branch_id = fanout["member_branch_ids"][0]
        status = self.graphctl("status", "--run-id", "RUN-1")
        branch = next(item for item in status["branches"] if item["branch_id"] == branch_id)
        self.assertEqual(branch["status"], "ready")
        manifest = self.control_manifest("skip", "NOT_APPLICABLE", branch)
        revision = status["state_revision"]
        with self.assertRaisesRegex(StateError, "INVALID_BRANCH_TRANSITION"):
            self.graphctl(
                "record", "skip", "--run-id", "RUN-1", "--branch-id", branch_id,
                "--reason-code", "NOT_APPLICABLE", "--evidence-manifest", str(manifest),
                "--op-id", "mandatory-skip",
            )
        self.assertEqual(self.graphctl("status", "--run-id", "RUN-1")["state_revision"], revision)

    def test_status_returns_incomplete_and_completed_attempt_timing(self):
        self.initialize()
        mapper = self.claim()
        running = self.graphctl("status", "--run-id", "RUN-1")
        mapper_status = next(item for item in running["branches"] if item["branch_id"] == mapper["branch_id"])
        self.assertEqual(mapper_status["attempt_count"], 1)
        self.assertFalse(mapper_status["timing_complete"])
        self.assertIsNone(mapper_status["wall_time_ms"])
        self.assertIsNone(mapper_status["active_duration_ms"])
        self.assertFalse(running["timing"]["overall"]["timing_complete"])
        self.assertIsNone(running["timing"]["overall"]["critical_path"])
        self._record_mapper(mapper)
        completed = self.graphctl("status", "--run-id", "RUN-1")
        mapper_status = next(item for item in completed["branches"] if item["branch_id"] == mapper["branch_id"])
        self.assertTrue(mapper_status["timing_complete"])
        self.assertEqual(mapper_status["attempt_count"], 1)
        self.assertIsNotNone(mapper_status["active_duration_ms"])
        bootstrap = next(item for item in completed["timing"]["stages"] if item["stage"] == "bootstrap")
        self.assertTrue(bootstrap["timing_complete"])

    def test_reversed_attempt_timestamp_fails_semantic_status_without_mutation(self):
        self.initialize()
        mapper = self.claim()
        self._record_mapper(mapper)
        database = self.store.db_path("albanian-live-translate", "RUN-1")
        with self.store.connect(database) as connection:
            connection.execute("DROP TRIGGER branch_attempt_identity_guard")
            connection.execute(
                "UPDATE branch_attempts SET finished_at='2000-01-01T00:00:00Z' WHERE branch_id=?",
                (mapper["branch_id"],),
            )
            connection.commit()
            revision = connection.execute("SELECT state_revision FROM runs").fetchone()[0]
        with self.assertRaisesRegex(StateError, "ATTEMPT_TIMESTAMP_INVALID"):
            self.graphctl("status", "--run-id", "RUN-1")
        with self.store.connect(database) as connection:
            self.assertEqual(connection.execute("SELECT state_revision FROM runs").fetchone()[0], revision)


class HelperRegisterTests(GraphCase):
    def test_retired_allowances_are_auditable_but_new_allowances_reject_them(self):
        _registry, _initialized, _command, _plan, allowance = self._materials()
        for model in ("gpt-5.6-luna", "gpt-5.6-sol", "gpt-5.6-terra"):
            retired = json.loads(json.dumps(allowance))
            for assignment in retired["assignments"]:
                assignment.update(model=model, reasoning_effort="max")
            for host in (None, "codex", "codex-astra", "cursor", "claude"):
                with self.subTest(model=model, host=host):
                    with self.assertRaisesRegex(ContractError, "MODEL_RETIRED"):
                        validate_allowance(retired, "RUN-HELPERS", host)
            record = validate_allowance(retired, "RUN-HELPERS", "codex-astra", historical=True)
            self.assertTrue(all(row["model"] == model for row in record["assignments"]))

    def test_historical_register_reads_and_settles_but_rejects_new_retired_dispatch(self):
        # The former catalog had no live family snapshot. Production initialization still rejects it.
        with patch("graph_engine.helper_register.validate_allowance", side_effect=lambda *args, **kwargs:
                   validate_allowance(*args, **{**kwargs, "historical": True, "plan": None})):
            registry, initialized, _command, _plan, _allowance = self._materials(
                model="gpt-5.6-luna", reasoning_effort="max",
            )
            request = self._request("historical-reservation")
            request.update(model="gpt-5.6-luna", reasoning_effort="max")
            with patch("graph_engine.helper_register.is_retired_model", return_value=False):
                registry.reserve(Path(initialized["register_path"]), initialized["context"], request)
        path, context = Path(initialized["register_path"]), initialized["context"]
        self.assertEqual(registry.status(path, context)["reservations"][request["request_id"]]["status"], "active")
        new_request = self._request("new-retired-launch")
        new_request.update(model="gpt-5.6-luna", reasoning_effort="max")
        for operation in (registry.preflight, registry.reserve):
            with self.assertRaisesRegex(ContractError, "MODEL_RETIRED"):
                operation(path, context, new_request)
        self.assertEqual(registry.settle(path, context, self._settlement(request))["code"], "SETTLED")

    def _assignment(
        self, assignment_id, parent_role, helper_role, commands,
        model="gpt-6.1-sol", reasoning_effort="low",
    ):
        required = [
            "fresh_model_effort_selection", "filesystem_confinement", "tool_confinement",
        ]
        if helper_role == "validation_executor":
            required.append("command_confinement")
        parent_capabilities = [
            {"effect": "filesystem_read", "action": "read", "target_ref": "repo:docs/"},
        ]
        parent_capabilities.extend(
            {"effect": "command", "action": "run", "target_ref": item["command_id"]}
            for item in commands
        )
        return {
            "assignment_id": assignment_id, "parent_role": parent_role,
            "helper_role": helper_role, "contract_revision": 1,
            "model": model, "reasoning_effort": reasoning_effort,
            "parent_capabilities": parent_capabilities,
            "scope_refs": ["repo:docs/"], "commands": commands,
            "checkpoint_policy": "observed_repository_state",
            "resource_keys": ["worktree"],
            "required_host_capabilities": required,
            "limits": {
                "children": 2, "concurrency": 1, "commands": 2,
                "time_seconds": 240, "output_tokens": 4000, "file_reads": 12,
            },
        }

    def _materials(
        self, unsupported=False, model="gpt-6.1-sol", reasoning_effort="low",
        observed_model=None, observed_effort=None, test_mode=False,
        fresh_selection=True,
    ):
        validation_command = {
            "command_id": "focused-tests",
            "argv": [sys.executable, "-m", "unittest", "tests.test_contracts"],
            "timeout_seconds": 120,
        }
        allowance = {
            "schema_version": 1, "allowance_id": "helpers-1", "run_id": "RUN-HELPERS",
            "assignments": [
                self._assignment(
                    "evidence", "tech_lead", "evidence_scout", [], model, reasoning_effort,
                ),
                self._assignment(
                    "validation", "senior_engineer", "validation_executor", [validation_command],
                    model, reasoning_effort,
                ),
            ],
            "shared_limits": {
                "children": 2, "concurrency": 1, "commands": 2,
                "time_seconds": 240, "output_tokens": 4000, "file_reads": 12,
            },
            "resources": [{"key": "worktree", "capacity": 1}],
        }
        if test_mode:
            allowance["schema_version"] = 2
            allowance["test_mode"] = {
                "disposable_repository": str(self.repo),
                "acknowledge_unenforced_isolation": True,
                "external_effects": "mocked",
            }
        allowance_path = self.repo / "docs" / "helper-allowance.json"
        allowance_path.write_bytes(canonical_bytes(allowance))
        task = self.task_v2()
        task["schema_version"] = 3
        task["task_id"] = "TASK-HELPERS"
        task["helper_allowance"] = {
            "ref": "repo:docs/helper-allowance.json",
            "sha256": sha256_bytes(allowance_path.read_bytes()),
        }
        plan = build_execution_plan("RUN-HELPERS", task, host="codex-astra")
        plan_path = self.repo / "docs" / "helper-plan.json"
        plan_path.write_bytes(canonical_bytes(plan))
        capabilities = {}
        for name in (
            "fresh_model_effort_selection", "filesystem_confinement", "tool_confinement",
            "command_confinement",
        ):
            unavailable = unsupported and (
                name == "filesystem_confinement" or (test_mode and name.endswith("_confinement"))
            )
            capabilities[name] = {
                "status": "unavailable" if unavailable else "verified",
                "source": "host_api",
                "uncertainty": "not exposed" if unavailable else "none observed",
            }
        if not fresh_selection:
            capabilities["fresh_model_effort_selection"]["status"] = "unverified"
        host_path = self.repo / "docs" / "host-observation.json"
        host_path.write_bytes(canonical_bytes({
            "schema_version": 1, "host_id": "local-host",
            "observed_at": "2026-09-12T00:00:00Z", "source": "host capability probe",
            "uncertainty": "trusted caller evidence only", "capabilities": capabilities,
            "supported_assignments": [{
                "model": observed_model or model,
                "reasoning_effort": observed_effort or reasoning_effort, "status": "verified",
                "source": "host_api", "uncertainty": "none observed",
            }],
        }))
        registry = HelperRegister()
        initialized = registry.initialize(
            self.root / "host-state", self.repo, "RUN-HELPERS", plan_path,
            allowance_path, host_path,
        )
        return registry, initialized, validation_command, plan, allowance

    def _request(self, request_id="request-1", assignment="evidence", command=None):
        helper_role = "validation_executor" if assignment == "validation" else "evidence_scout"
        parent_role = "senior_engineer" if assignment == "validation" else "tech_lead"
        checkpoint = self.repo / "docs" / ("checkpoint-" + request_id + ".json")
        checkpoint.write_text(json.dumps({"request": request_id, "dirty": True}), encoding="utf-8")
        checkpoint_ref = (
            "repo:docs/" + checkpoint.name + "#sha256=" + sha256_bytes(checkpoint.read_bytes())
        )
        return {
            "schema_version": 1, "request_id": request_id, "assignment_id": assignment,
            "parent_role": parent_role, "helper_role": helper_role, "contract_revision": 1,
            "model": "gpt-6.1-sol", "reasoning_effort": "low",
            "scope_refs": ["repo:docs/"], "commands": [] if command is None else [command],
            "checkpoint_ref": checkpoint_ref, "resource_keys": ["worktree"],
            "budgets": {"time_seconds": 60, "output_tokens": 1000, "file_reads": 3},
        }

    @staticmethod
    def _settlement(request, state="failed"):
        return {
            "schema_version": 1, "request_id": request["request_id"],
            "request_digest": sha256_bytes(canonical_bytes(request)),
            "terminal_state": state, "evidence_refs": [],
            "uncertainty": "host execution evidence only",
            "session_identity_sha256": "a" * 64, "usage_ref": None,
        }

    def test_plan_binds_allowance_and_register_context_is_immutable(self):
        registry, initialized, _command, plan, allowance = self._materials()
        self.assertEqual(plan["schema_version"], 3)
        self.assertNotIn("plan_digest", allowance)
        self.assertEqual(
            plan["helper_allowance"]["sha256"], initialized["context"]["allowance_digest"],
        )
        self.assertEqual(plan["plan_digest"], initialized["context"]["plan_digest"])
        self.assertEqual(
            initialized["context"]["allowance_payload_digest"],
            sha256_bytes(canonical_bytes(validate_allowance(allowance, "RUN-HELPERS", "codex-astra"))),
        )
        self.assertEqual(
            Path(initialized["context"]["register_path"]), Path(initialized["register_path"]),
        )
        replay = registry.initialize(
            self.root / "host-state", self.repo, "RUN-HELPERS",
            self.repo / "docs" / "helper-plan.json",
            self.repo / "docs" / "helper-allowance.json",
            self.repo / "docs" / "host-observation.json",
        )
        self.assertEqual(replay["code"], "REPLAYED")

    def test_runtime_allowance_and_checkpoint_are_bound_to_runtime_home(self):
        _legacy_registry, _legacy_initialized, _command, plan, allowance = self._materials()
        runtime_home = self.root / "runtime-helper-home"
        artifact_dir = runtime_home / "artifacts" / "RUN-HELPERS"
        artifact_dir.mkdir(parents=True)
        scope = "runtime:artifacts/RUN-HELPERS/"
        for assignment in allowance["assignments"]:
            assignment["scope_refs"] = [scope]
            assignment["parent_capabilities"][0]["target_ref"] = scope
        allowance_path = artifact_dir / "helper-allowance.json"
        allowance_path.write_bytes(canonical_bytes(allowance))
        plan["helper_allowance"] = {
            "ref": scope + allowance_path.name,
            "sha256": sha256_bytes(allowance_path.read_bytes()),
        }
        plan["plan_digest"] = sha256_bytes(canonical_bytes({
            key: value for key, value in plan.items() if key != "plan_digest"
        }))
        plan_path = self.repo / "docs" / "runtime-helper-plan.json"
        plan_path.write_bytes(canonical_bytes(plan))
        registry = HelperRegister()
        initialized = registry.initialize(
            runtime_home, self.repo, "RUN-HELPERS", plan_path,
            allowance_path, self.repo / "docs" / "host-observation.json",
        )
        register_path, context = Path(initialized["register_path"]), initialized["context"]
        self.assertEqual(context["allowance_ref"], scope + allowance_path.name)
        self.assertEqual(registry.status(register_path, context)["code"], "STATUS")
        with self.assertRaisesRegex(ContractError, "ALLOWANCE_REF_MISMATCH"):
            registry.initialize(
                runtime_home, self.repo, "RUN-HELPERS", plan_path,
                self.repo / "docs" / "helper-allowance.json",
                self.repo / "docs" / "host-observation.json",
            )

        checkpoint = artifact_dir / "checkpoint.json"
        checkpoint.write_text('{"state":"observed"}', encoding="utf-8")
        request = self._request("runtime-checkpoint")
        request["scope_refs"] = [scope]
        request["checkpoint_ref"] = scope + checkpoint.name + "#sha256=" + sha256_bytes(checkpoint.read_bytes())
        self.assertEqual(registry.preflight(register_path, context, request)["code"], "PREFLIGHT_READY")
        self.assertEqual(registry.reserve(register_path, context, request)["code"], "RESERVED")

        outside_scope = dict(request, request_id="outside-scope", scope_refs=["runtime:artifacts/other/"])
        with self.assertRaisesRegex(ContractError, "SCOPE_EXCEEDED"):
            registry.preflight(register_path, context, outside_scope)
        wrong_root = dict(request, request_id="wrong-root", checkpoint_ref=(
            "repo:docs/" + checkpoint.name + "#sha256=" + sha256_bytes(checkpoint.read_bytes())
        ))
        with self.assertRaisesRegex(ContractError, "SCOPE_EXCEEDED"):
            registry.preflight(register_path, context, wrong_root)

        allowance_path.write_bytes(canonical_bytes({**allowance, "allowance_id": "changed"}))
        with self.assertRaisesRegex(HelperRegisterError, "REGISTER_BINDING_MISMATCH"):
            registry.status(register_path, context)

    def test_runtime_allowance_ref_rejects_traversal(self):
        _registry, _initialized, _command, plan, _allowance = self._materials()
        plan["helper_allowance"]["ref"] = "runtime:artifacts/../outside.json"
        plan["plan_digest"] = sha256_bytes(canonical_bytes({
            key: value for key, value in plan.items() if key != "plan_digest"
        }))
        plan_path = self.repo / "docs" / "unsafe-helper-plan.json"
        plan_path.write_bytes(canonical_bytes(plan))
        with self.assertRaisesRegex(ContractError, "PATH_TRAVERSAL"):
            HelperRegister().initialize(
                self.root / "unsafe-helper-home", self.repo, "RUN-HELPERS", plan_path,
                self.repo / "docs" / "helper-allowance.json",
                self.repo / "docs" / "host-observation.json",
            )

    def test_reopened_register_rejects_mutated_immutable_payloads_and_identities(self):
        registry, initialized, _command, _plan, _allowance = self._materials()
        path, context = Path(initialized["register_path"]), initialized["context"]
        original = path.read_bytes()
        mutations = (
            ("allowance", lambda record: record["allowance"]["shared_limits"].update(children=3), "status"),
            ("host", lambda record: record["host_observation"].update(uncertainty="changed"), "preflight"),
            ("reference", lambda record: record.update(allowance_ref="repo:docs/other.json"), "reserve"),
            ("repository", lambda record: record["repository_identity"].update(inode=123), "reopen"),
        )
        for name, mutate, operation in mutations:
            with self.subTest(name=name, operation=operation):
                record = json.loads(original)
                mutate(record)
                path.write_bytes(canonical_bytes(record))
                reopened = HelperRegister()
                with self.assertRaisesRegex(HelperRegisterError, "REGISTER_INVALID"):
                    if operation == "preflight":
                        reopened.preflight(path, context, self._request("mutated-host"))
                    elif operation == "reserve":
                        reopened.reserve(path, context, self._request("mutated-reference"))
                    else:
                        reopened.status(path, context)
                path.write_bytes(original)

    def test_initialization_replay_compares_all_immutable_inputs(self):
        registry, initialized, _command, _plan, _allowance = self._materials()
        host_path = self.repo / "docs" / "host-observation.json"
        host = json.loads(host_path.read_text(encoding="utf-8"))
        host["uncertainty"] = "new observation bytes"
        host_path.write_bytes(canonical_bytes(host))
        with self.assertRaisesRegex(HelperRegisterError, "INITIALIZATION_CONFLICT"):
            registry.initialize(
                self.root / "host-state", self.repo, "RUN-HELPERS",
                self.repo / "docs" / "helper-plan.json",
                self.repo / "docs" / "helper-allowance.json", host_path,
            )
        self.assertEqual(
            registry.status(Path(initialized["register_path"]), initialized["context"])["code"],
            "STATUS",
        )

    def test_same_run_cannot_reset_budgets_with_a_replacement_plan(self):
        registry, initialized, _command, plan, allowance = self._materials()
        path, context = Path(initialized["register_path"]), initialized["context"]
        registry.reserve(path, context, self._request("used-budget"))
        original_allowance = canonical_bytes(allowance)
        original_plan = canonical_bytes(plan)

        changed_allowance = json.loads(original_allowance)
        changed_allowance["allowance_id"] = "helpers-replacement"
        allowance_path = self.repo / "docs" / "helper-allowance.json"
        allowance_path.write_bytes(canonical_bytes(changed_allowance))
        changed_plan = json.loads(original_plan)
        changed_plan["helper_allowance"]["sha256"] = sha256_bytes(allowance_path.read_bytes())
        changed_plan.pop("plan_digest")
        changed_plan["plan_digest"] = sha256_bytes(canonical_bytes(changed_plan))
        plan_path = self.repo / "docs" / "helper-plan.json"
        plan_path.write_bytes(canonical_bytes(changed_plan))

        with self.assertRaisesRegex(HelperRegisterError, "INITIALIZATION_CONFLICT"):
            registry.initialize(
                self.root / "host-state", self.repo, "RUN-HELPERS", plan_path,
                allowance_path, self.repo / "docs" / "host-observation.json",
            )
        self.assertEqual(
            len(list((self.root / "host-state" / "helper-registers").glob("*/register.json"))),
            1,
        )

        allowance_path.write_bytes(original_allowance)
        plan_path.write_bytes(original_plan)
        status = registry.status(path, context)
        self.assertEqual(status["usage"]["children"], 1)

    def test_malformed_nested_register_returns_structured_invalid_error(self):
        registry, initialized, _command, _plan, _allowance = self._materials()
        path, context = Path(initialized["register_path"]), initialized["context"]
        record = json.loads(path.read_bytes())
        record["usage"] = None
        path.write_bytes(canonical_bytes(record))

        with self.assertRaisesRegex(HelperRegisterError, "REGISTER_INVALID"):
            registry.status(path, context)

        context_path = self.root / "malformed-context.json"
        context_path.write_bytes(canonical_bytes(context))
        script = Path(__file__).parents[1] / "scripts" / "helper-register.py"
        completed = subprocess.run(
            [
                sys.executable, str(script), "status", "--register", str(path),
                "--context", str(context_path),
            ],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False,
        )
        self.assertEqual(completed.returncode, 4)
        self.assertEqual(completed.stderr, "")
        self.assertEqual(
            json.loads(completed.stdout), {"ok": False, "code": "REGISTER_INVALID"},
        )

    def test_reservation_replay_precedes_checkpoint_and_authority_revalidation(self):
        registry, initialized, _command, _plan, _allowance = self._materials()
        path, context = Path(initialized["register_path"]), initialized["context"]
        request = self._request("durable-replay")
        self.assertTrue(registry.reserve(path, context, request)["new_dispatch_authorized"])
        checkpoint_body = request["checkpoint_ref"][5:].split("#sha256=", 1)[0]
        checkpoint = self.repo / checkpoint_body
        checkpoint.write_text("changed", encoding="utf-8")
        replay = registry.reserve(path, context, request)
        self.assertEqual((replay["code"], replay["new_dispatch_authorized"]), ("REPLAYED", False))
        checkpoint.unlink()
        self.assertEqual(registry.reserve(path, context, request)["code"], "REPLAYED")
        for field, value in (
            ("scope_refs", ["repo:docs/artifacts/"]),
            ("assignment_id", "validation"),
        ):
            changed = json.loads(json.dumps(request))
            changed[field] = value
            with self.subTest(field=field), self.assertRaisesRegex(
                HelperRegisterError, "RESERVATION_CONFLICT",
            ):
                registry.reserve(path, context, changed)

    def test_state_root_and_register_location_are_bound_to_context(self):
        registry, initialized, _command, _plan, _allowance = self._materials()
        original_path = Path(initialized["register_path"])
        alternate = registry.initialize(
            self.root / "alternate-state", self.repo, "RUN-HELPERS",
            self.repo / "docs" / "helper-plan.json",
            self.repo / "docs" / "helper-allowance.json",
            self.repo / "docs" / "host-observation.json",
        )
        self.assertNotEqual(initialized["context"]["register_id"], alternate["context"]["register_id"])
        with self.assertRaisesRegex(HelperRegisterError, "REGISTER_BINDING_MISMATCH"):
            registry.status(Path(alternate["register_path"]), initialized["context"])
        copied_directory = self.root / "copied" / initialized["context"]["register_id"]
        copied_directory.mkdir(parents=True)
        copied = copied_directory / "register.json"
        copied.write_bytes(original_path.read_bytes())
        with self.assertRaisesRegex(HelperRegisterError, "REGISTER_BINDING_MISMATCH"):
            registry.status(copied, initialized["context"])

    def test_mutations_reject_external_register_paths_before_touching_locks(self):
        registry, initialized, _command, _plan, _allowance = self._materials()
        request = self._request("external-path")
        settlement = self._settlement(request)
        for operation, value in (("reserve", request), ("settle", settlement)):
            for lock_exists in (False, True):
                with self.subTest(operation=operation, lock_exists=lock_exists):
                    directory = self.root / "external" / operation / str(lock_exists)
                    directory.mkdir(parents=True)
                    register_path = directory / "register.json"
                    register_path.write_bytes(b"external register sentinel")
                    lock_path = directory / "register.lock"
                    if lock_exists:
                        lock_path.write_bytes(b"external lock sentinel")
                    before = {
                        path.name: path.read_bytes()
                        for path in directory.iterdir()
                    }
                    with self.assertRaisesRegex(
                        HelperRegisterError, "REGISTER_BINDING_MISMATCH",
                    ):
                        getattr(registry, operation)(
                            register_path, initialized["context"], value,
                        )
                    after = {
                        path.name: path.read_bytes()
                        for path in directory.iterdir()
                    }
                    self.assertEqual(after, before)

    def test_missing_observed_host_restriction_blocks_without_reservation(self):
        registry, initialized, _command, _plan, _allowance = self._materials(unsupported=True)
        request = self._request()
        result = registry.preflight(
            Path(initialized["register_path"]), initialized["context"], request,
        )
        self.assertEqual((result["ok"], result["code"]), (False, "BLOCKED_UNSUPPORTED"))
        self.assertEqual(result["missing_host_capabilities"], ["filesystem_confinement"])
        status = registry.status(Path(initialized["register_path"]), initialized["context"])
        self.assertEqual(status["reservations"], {})

    def test_test_mode_reserves_and_labels_unenforced_isolation_without_faking_observation(self):
        registry, initialized, command, _plan, _allowance = self._materials(
            unsupported=True, test_mode=True,
        )
        path, context = Path(initialized["register_path"]), initialized["context"]
        request = self._request("cooperative-validation", "validation", command)
        results = [initialized, registry.preflight(path, context, request),
                   registry.reserve(path, context, request), registry.reserve(path, context, request),
                   registry.settle(path, context, self._settlement(request, "succeeded")),
                   registry.settle(path, context, self._settlement(request, "succeeded")),
                   registry.status(path, context)]
        for result in results:
            with self.subTest(code=result["code"]):
                self.assertTrue(result["ok"])
                self.assertEqual(result["execution_mode"], "cooperative_test")
                self.assertFalse(result["production_evidence"])
                self.assertEqual(result["unenforced_capabilities"], [
                    "command_confinement", "filesystem_confinement", "tool_confinement",
                ])
        self.assertFalse(results[3]["new_dispatch_authorized"])
        record = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(record["host_observation"]["capabilities"]["filesystem_confinement"]["status"], "unavailable")
        self.assertEqual(results[-1]["usage"]["children"], 1)

    def test_test_mode_still_blocks_unverified_model_and_fresh_assignment_support(self):
        registry, initialized, _command, _plan, _allowance = self._materials(
            unsupported=True, test_mode=True, observed_model="gpt-5.6-sol",
        )
        path, context = Path(initialized["register_path"]), initialized["context"]
        result = registry.reserve(path, context, self._request())
        self.assertEqual(result["code"], "BLOCKED_UNSUPPORTED")
        self.assertEqual(result["missing_host_capabilities"], ["model_effort_assignment"])
        self.assertFalse(result["production_evidence"])
        self.assertEqual(registry.status(path, context)["reservations"], {})

    def test_test_mode_does_not_relax_scope_commands_or_shared_budgets(self):
        registry, initialized, command, _plan, _allowance = self._materials(
            unsupported=True, test_mode=True,
        )
        path, context = Path(initialized["register_path"]), initialized["context"]
        wrong_scope = self._request("outside")
        wrong_scope["scope_refs"] = ["repo:src/"]
        with self.assertRaisesRegex(ContractError, "SCOPE_EXCEEDED"):
            registry.reserve(path, context, wrong_scope)
        wrong_command = self._request("wrong-command", "validation", command)
        wrong_command["commands"][0] = {**command, "argv": [sys.executable, "-V"]}
        with self.assertRaisesRegex(ContractError, "COMMAND_NOT_APPROVED"):
            registry.reserve(path, context, wrong_command)
        for request_id in ("one", "two"):
            request = self._request(request_id)
            registry.reserve(path, context, request)
            registry.settle(path, context, self._settlement(request))
        with self.assertRaisesRegex(HelperRegisterError, "SHARED_LIMIT_EXCEEDED"):
            registry.reserve(path, context, self._request("three"))

    def test_test_mode_requires_explicit_versioned_acknowledgment(self):
        _registry, _initialized, _command, _plan, allowance = self._materials(test_mode=True)
        candidates = []
        for field, value in (("acknowledge_unenforced_isolation", False),
                             ("acknowledge_unenforced_isolation", 1),
                             ("external_effects", "live"),
                             ("disposable_repository", "relative/repo")):
            candidate = json.loads(json.dumps(allowance))
            candidate["test_mode"][field] = value
            candidates.append(candidate)
        candidates.append({**allowance, "schema_version": 1})
        candidates.append({key: value for key, value in allowance.items() if key != "test_mode"})
        for candidate in candidates:
            with self.subTest(candidate=candidate), self.assertRaises(ContractError):
                validate_allowance(candidate, "RUN-HELPERS", "codex-astra")

    def test_test_mode_requires_verified_fresh_model_selection(self):
        registry, initialized, _command, _plan, _allowance = self._materials(
            unsupported=True, test_mode=True, fresh_selection=False,
        )
        path, context = Path(initialized["register_path"]), initialized["context"]
        result = registry.preflight(path, context, self._request())
        self.assertEqual(result["code"], "BLOCKED_UNSUPPORTED")
        self.assertEqual(result["missing_host_capabilities"], ["fresh_model_effort_selection"])
        self.assertEqual(registry.status(path, context)["reservations"], {})

    def test_test_mode_rejects_wrong_repository_before_register_initialization(self):
        registry, _initialized, _command, plan, allowance = self._materials(test_mode=True)
        allowance["test_mode"]["disposable_repository"] = str(self.root / "different-repo")
        allowance_path = self.repo / "docs" / "helper-allowance.json"
        allowance_path.write_bytes(canonical_bytes(allowance))
        plan["helper_allowance"]["sha256"] = sha256_bytes(allowance_path.read_bytes())
        unsigned = {key: value for key, value in plan.items() if key != "plan_digest"}
        plan["plan_digest"] = sha256_bytes(canonical_bytes(unsigned))
        plan_path = self.repo / "docs" / "helper-plan.json"
        plan_path.write_bytes(canonical_bytes(plan))
        state_root = self.root / "different-state"
        with self.assertRaisesRegex(HelperRegisterError, "TEST_REPOSITORY_REQUIRED"):
            registry.initialize(state_root, self.repo, "RUN-HELPERS", plan_path,
                                allowance_path, self.repo / "docs" / "host-observation.json")
        self.assertFalse((state_root / "helper-registers").exists())

    def test_test_mode_cannot_change_after_approval(self):
        registry, initialized, _command, _plan, allowance = self._materials(test_mode=True)
        allowance["schema_version"] = 1
        del allowance["test_mode"]
        (self.repo / "docs" / "helper-allowance.json").write_bytes(canonical_bytes(allowance))
        with self.assertRaisesRegex(HelperRegisterError, "REGISTER_BINDING_MISMATCH"):
            registry.status(Path(initialized["register_path"]), initialized["context"])

    def test_test_mode_rechecks_disposable_repository_binding(self):
        registry, initialized, _command, _plan, _allowance = self._materials(test_mode=True)
        with patch("graph_engine.helper_register.tempfile.gettempdir", return_value=str(self.root / "other")):
            with self.assertRaisesRegex(HelperRegisterError, "TEST_REPOSITORY_REQUIRED"):
                registry.status(Path(initialized["register_path"]), initialized["context"])

    def test_approved_host_supported_assignment_override_is_preserved_exactly(self):
        registry, initialized, _command, _plan, _allowance = self._materials(
            model="gpt-6-astra", reasoning_effort="medium",
        )
        request = self._request("astra-override")
        request["model"] = "gpt-6-astra"
        request["reasoning_effort"] = "medium"
        result = registry.preflight(
            Path(initialized["register_path"]), initialized["context"], request,
        )
        self.assertEqual(result["code"], "PREFLIGHT_READY")

    def test_revision_twelve_initialization_does_not_read_the_live_catalog(self):
        def approved_plan(run_id, task, host):
            return reconstruct_execution_plan(run_id, task, {"host": "codex", "catalog_revision": 12})

        with patch("tests.test_graph_hardening.build_execution_plan", side_effect=approved_plan), \
                patch("graph_engine.hosts.native_catalog", side_effect=AssertionError("cache lookup")):
            registry, initialized, _, plan, _ = self._materials(model="gpt-6.2-sol")
            self.assertEqual(12, plan["catalog_revision"])
            self.assertEqual({}, registry.status(Path(initialized["register_path"]), initialized["context"])["reservations"])

    def test_helper_initialization_uses_the_approved_catalog_after_refresh(self):
        options = {"gpt-7-sol": ("low",), "gpt-8-astra": ("medium", "high")}
        with patch("graph_engine.hosts.native_catalog", side_effect=[options, {}]):
            registry, initialized, _, _, _ = self._materials(model="gpt-7-sol")
        request = self._request("new-helper")
        request.update(model="gpt-7-sol", reasoning_effort="low")
        result = registry.preflight(Path(initialized["register_path"]), initialized["context"], request)
        self.assertEqual("PREFLIGHT_READY", result["code"])

    def test_helper_allowances_accept_selected_models_from_each_harness(self):
        _registry, _initialized, _command, _plan, allowance = self._materials()
        selections = [("codex-astra", "gpt-6-sol", "medium"),
                                    ("codex-astra", "gpt-6.1-sol", "low"),
                                    ("claude", "claude-opus-5", "medium"),
                                    ("claude", "claude-sonnet-5", "low"),
                                    ("claude", "claude-opus-5-5", "high"),
                                    ("claude", "claude-sonnet-5-5", "low"),
                                    ("cursor", "grok-4.7", "medium"),
                                    ("cursor", "gemini-3.8-flash", "low")]
        selections.extend((host, "gpt-6.1-terra", effort)
                          for host in ("codex", "codex-astra")
                          for effort in ("low", "medium", "high", "xhigh", "max", "ultra"))
        for host, model, effort in selections:
            selected = json.loads(json.dumps(allowance))
            for assignment in selected["assignments"]:
                assignment.update(model=model, reasoning_effort=effort)
            with self.subTest(host=host, model=model):
                normalized = validate_allowance(selected, "RUN-HELPERS", host)
                self.assertTrue(all(row["model"] == model for row in normalized["assignments"]))
                self.assertTrue(all(row["reasoning_effort"] == effort for row in normalized["assignments"]))
                self.assertEqual(validate_allowance(selected, "RUN-HELPERS", host, historical=True), normalized)

    def test_terra_helper_preflight_retains_capability_and_assignment_checks(self):
        registry, initialized, _command, _plan, _allowance = self._materials(
            model="gpt-6.1-terra", reasoning_effort="ultra",
        )
        path, context = Path(initialized["register_path"]), initialized["context"]
        request = self._request("terra-helper")
        request.update(model="gpt-6.1-terra", reasoning_effort="ultra")
        with patch("graph_engine.hosts.native_catalog", side_effect=AssertionError("cache lookup")):
            self.assertEqual(registry.preflight(path, context, request)["code"], "PREFLIGHT_READY")
        request["reasoning_effort"] = "high"
        with self.assertRaisesRegex(ContractError, "HELPER_ASSIGNMENT_MISMATCH"):
            registry.preflight(path, context, request)
        self.assertEqual(registry.status(path, context)["reservations"], {})

    def test_revision_nine_helper_allowance_cannot_acquire_terra_authority(self):
        from graph_engine.execution import reconstruct_execution_plan

        def revision_nine_plan(run_id, task, host):
            return reconstruct_execution_plan(run_id, task, {
                "host": host, "catalog_revision": 9, "code_review_panel_version": 1,
                "simplification_review_version": 1, "capability_projection_version": 1,
            })

        with patch("tests.test_graph_hardening.build_execution_plan", side_effect=revision_nine_plan):
            registry, initialized, _command, plan, allowance = self._materials()
        self.assertEqual(plan["catalog_revision"], 9)
        path, context = Path(initialized["register_path"]), initialized["context"]
        request = self._request("new-terra-authority")
        request.update(model="gpt-6.1-terra", reasoning_effort="ultra")
        with self.assertRaisesRegex(ContractError, "HELPER_ASSIGNMENT_MISMATCH"):
            registry.preflight(path, context, request)
        self.assertEqual(registry.status(path, context)["reservations"], {})
        for assignment in allowance["assignments"]:
            assignment.update(model="gpt-6.1-terra", reasoning_effort="ultra")
        (self.repo / "docs" / "helper-allowance.json").write_bytes(canonical_bytes(allowance))
        with self.assertRaisesRegex(HelperRegisterError, "REGISTER_BINDING_MISMATCH"):
            registry.preflight(path, context, request)

    def test_muse_graph_option_does_not_create_helper_runtime_authority(self):
        _registry, _initialized, _command, _plan, allowance = self._materials()
        selected = json.loads(json.dumps(allowance))
        for assignment in selected["assignments"]:
            assignment.update(model="opencode-go/muse-spark-1.3-contributor", reasoning_effort="low")
        with self.assertRaisesRegex(ContractError, "HELPER_RUNTIME_UNSUPPORTED"):
            validate_allowance(selected, "RUN-HELPERS", "codex-astra")

    def test_observed_assignment_mismatch_blocks_without_substitution(self):
        registry, initialized, _command, _plan, _allowance = self._materials(
            observed_model="gpt-5.6-sol", observed_effort="high",
        )
        result = registry.preflight(
            Path(initialized["register_path"]), initialized["context"], self._request("host-mismatch"),
        )
        self.assertEqual((result["ok"], result["code"]), (False, "BLOCKED_UNSUPPORTED"))
        self.assertEqual(result["missing_host_capabilities"], ["model_effort_assignment"])

    def test_assignment_scope_command_and_mandatory_resource_keys_fail_closed(self):
        registry, initialized, command, _plan, _allowance = self._materials()
        path = Path(initialized["register_path"])
        wrong_model = self._request("wrong-model")
        wrong_model["model"] = "gpt-5.6-sol"
        wrong_scope = self._request("wrong-scope")
        wrong_scope["scope_refs"] = ["repo:src/"]
        missing_resource = self._request("missing-resource")
        missing_resource["resource_keys"] = []
        wrong_command = self._request("wrong-command", "validation", command)
        wrong_command["commands"][0] = {**command, "argv": [sys.executable, "-V"]}
        for request in (wrong_model, wrong_scope, missing_resource, wrong_command):
            with self.subTest(request=request["request_id"]), self.assertRaises(ContractError):
                registry.preflight(path, initialized["context"], request)

    def test_allowance_requires_declared_resources_and_assignment_keys(self):
        _registry, _initialized, _command, _plan, allowance = self._materials()
        no_resources = json.loads(json.dumps(allowance))
        no_resources["resources"] = []
        no_assignment_resources = json.loads(json.dumps(allowance))
        no_assignment_resources["assignments"][0]["resource_keys"] = []
        for candidate in (no_resources, no_assignment_resources):
            with self.subTest(candidate=candidate), self.assertRaisesRegex(
                ContractError, "INVALID_LIST",
            ):
                validate_allowance(candidate, "RUN-HELPERS", "codex-astra")

    def test_allowance_may_not_exceed_approved_parent_capabilities(self):
        _registry, _initialized, _command, _plan, allowance = self._materials()
        exceeded_scope = json.loads(json.dumps(allowance))
        exceeded_scope["assignments"][0]["scope_refs"] = ["repo:src/"]
        exceeded_command = json.loads(json.dumps(allowance))
        exceeded_command["assignments"][1]["parent_capabilities"] = [
            {"effect": "filesystem_read", "action": "read", "target_ref": "repo:docs/"},
        ]
        for candidate in (exceeded_scope, exceeded_command):
            with self.subTest(candidate=candidate["assignments"]), self.assertRaisesRegex(
                ContractError, "PARENT_AUTHORITY_EXCEEDED",
            ):
                validate_allowance(candidate, "RUN-HELPERS", "codex-astra")

    def test_settlement_releases_only_active_resources_and_never_refunds_budgets(self):
        registry, initialized, command, _plan, _allowance = self._materials()
        path, context = Path(initialized["register_path"]), initialized["context"]
        first = self._request("validation-1", "validation", command)
        reserved = registry.reserve(path, context, first)
        self.assertEqual(registry.reserve(path, context, first)["code"], "REPLAYED")
        settlement = self._settlement(first)
        self.assertEqual(registry.settle(path, context, settlement)["code"], "SETTLED")
        self.assertEqual(registry.settle(path, context, settlement)["code"], "REPLAYED")
        changed = dict(first)
        changed["budgets"] = {**first["budgets"], "output_tokens": 999}
        with self.assertRaisesRegex(HelperRegisterError, "RESERVATION_CONFLICT"):
            registry.reserve(path, context, changed)
        second = self._request("validation-2", "validation", command)
        registry.reserve(path, context, second)
        registry.settle(path, context, self._settlement(second, "replaced"))
        status = registry.status(path, context)
        self.assertEqual(status["usage"]["children"], 2)
        self.assertEqual(status["usage"]["commands"], 2)
        self.assertEqual(status["active_concurrency"], 0)
        self.assertEqual(status["active_resources"]["worktree"], 0)
        with self.assertRaisesRegex(HelperRegisterError, "SHARED_LIMIT_EXCEEDED"):
            registry.reserve(path, context, self._request("validation-3", "validation", command))
        self.assertEqual(reserved["request_digest"], settlement["request_digest"])

    def test_cross_process_lock_allows_only_one_atomic_active_reservation(self):
        registry, initialized, _command, _plan, _allowance = self._materials()
        context_path = self.root / "context.json"
        context_path.write_bytes(canonical_bytes(initialized["context"]))
        request_paths = []
        for request_id in ("parallel-1", "parallel-2"):
            path = self.root / (request_id + ".json")
            path.write_bytes(canonical_bytes(self._request(request_id)))
            request_paths.append(path)
        script = Path(__file__).parents[1] / "scripts" / "helper-register.py"
        processes = [subprocess.Popen(
            [sys.executable, str(script), "reserve", "--register", initialized["register_path"],
             "--context", str(context_path), "--request", str(request_path)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        ) for request_path in request_paths]
        results = []
        for process in processes:
            stdout, stderr = process.communicate(timeout=15)
            self.assertEqual(stderr, "")
            results.append(json.loads(stdout))
        self.assertEqual(
            sorted(result["code"] for result in results),
            ["RESERVED", "SHARED_LIMIT_EXCEEDED"],
        )
        status = registry.status(Path(initialized["register_path"]), initialized["context"])
        self.assertEqual((status["usage"]["children"], status["active_concurrency"]), (1, 1))

    def test_interrupted_atomic_replace_preserves_prior_register(self):
        _registry, initialized, _command, _plan, _allowance = self._materials()
        path, context = Path(initialized["register_path"]), initialized["context"]
        failing = HelperRegister(
            lambda _point: (_ for _ in ()).throw(RuntimeError("interrupted")),
        )
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            failing.reserve(path, context, self._request("interrupted"))
        clean = HelperRegister()
        self.assertEqual(clean.status(path, context)["reservations"], {})
        self.assertTrue(list(path.parent.glob(".register.*.tmp")))
        self.assertEqual(
            clean.reserve(path, context, self._request("interrupted"))["code"], "RESERVED",
        )

    def test_ledger_operates_through_public_persistence_port(self):
        registry, initialized, _command, _plan, _allowance = self._materials()

        class PublicOnlyPort:
            def __init__(self, repository):
                self.repository = repository

            def read_bound(self, register_path, context):
                return self.repository.read_bound(register_path, context)

            def transaction(self, register_path, context):
                return self.repository.transaction(register_path, context)

        registry.ledger = HelperReservationLedger(PublicOnlyPort(registry.repository))
        path, context = Path(initialized["register_path"]), initialized["context"]
        request = self._request("public-port")
        self.assertEqual(registry.preflight(path, context, request)["code"], "PREFLIGHT_READY")
        reserved = registry.reserve(path, context, request)
        self.assertEqual(reserved["code"], "RESERVED")
        self.assertEqual(registry.settle(path, context, self._settlement(request))["code"], "SETTLED")
        self.assertEqual(registry.status(path, context)["usage"]["children"], 1)


class TimingMetricTests(unittest.TestCase):
    def setUp(self):
        import sqlite3
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript("""
        CREATE TABLE nodes(branch_id TEXT PRIMARY KEY,run_id TEXT,node_key TEXT,role TEXT,stage TEXT,
          generation INTEGER,status TEXT,retry_count INTEGER,max_retries INTEGER,envelope_json TEXT,
          started_at TEXT,finished_at TEXT);
        CREATE TABLE branch_attempts(run_id TEXT,branch_id TEXT,attempt_number INTEGER,attempt_id TEXT,
          claim_digest TEXT,started_at TEXT,finished_at TEXT,outcome TEXT);
        CREATE TABLE operations(run_id TEXT,resulting_revision INTEGER,response_json TEXT);
        CREATE TABLE joins(join_id TEXT PRIMARY KEY,run_id TEXT);
        CREATE TABLE join_members(join_id TEXT,branch_id TEXT,mandatory INTEGER);
        CREATE TABLE fanouts(fanout_id TEXT PRIMARY KEY,run_id TEXT);
        CREATE TABLE fanout_dependencies(fanout_id TEXT,before_branch_id TEXT,after_branch_id TEXT,reason TEXT);
        """)

    def tearDown(self):
        self.connection.close()

    def _node(self, branch_id, started, finished):
        self.connection.execute(
            "INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (branch_id, "RUN", branch_id, "role", "delivery", 0, "succeeded", 0, 1, "{}", started, finished),
        )

    def _attempt(self, branch_id, number, started, finished):
        self.connection.execute(
            "INSERT INTO branch_attempts VALUES(?,?,?,?,?,?,?,?)",
            ("RUN", branch_id, number, branch_id + str(number), "a" * 64, started, finished, "succeeded"),
        )

    def test_exact_overlap_slowest_and_critical_path_metrics(self):
        for branch_id, start, finish in (("A", 1, 5), ("B", 2, 7), ("C", 7, 9)):
            self._node(branch_id, "2026-01-01T00:00:0{}Z".format(start), "2026-01-01T00:00:0{}Z".format(finish))
            self._attempt(branch_id, 1, "2026-01-01T00:00:0{}Z".format(start), "2026-01-01T00:00:0{}Z".format(finish))
        self.connection.execute("INSERT INTO fanouts VALUES('F','RUN')")
        self.connection.execute("INSERT INTO fanout_dependencies VALUES('F','B','C','ordered')")
        timing = compute_timing(self.connection, {
            "run_id": "RUN", "status": "complete", "started_at": "2026-01-01T00:00:00Z",
            "finished_at": "2026-01-01T00:00:10Z",
        })
        stage = timing["stages"][0]
        self.assertEqual(timing["run"]["wall_time_ms"], 10000)
        self.assertEqual((stage["wall_time_ms"], stage["overlap_time_ms"]), (8000, 3000))
        self.assertEqual(stage["slowest_branch"], {"branch_id": "B", "active_duration_ms": 5000})
        self.assertEqual(stage["critical_path"], {"branch_ids": ["B", "C"], "active_duration_ms": 7000})

    def test_retry_lifecycle_and_microsecond_flooring(self):
        self._node("R", "2026-01-01T00:00:01Z", "2026-01-01T00:00:06Z")
        self._attempt("R", 1, "2026-01-01T00:00:01Z", "2026-01-01T00:00:02Z")
        self._attempt("R", 2, "2026-01-01T00:00:04Z", "2026-01-01T00:00:06Z")
        timing = compute_timing(self.connection, {
            "run_id": "RUN", "status": "complete", "started_at": "2026-01-01T00:00:00Z",
            "finished_at": "2026-01-01T00:00:01.001500Z",
        })
        self.assertEqual(timing["branches"]["R"]["wall_time_ms"], 5000)
        self.assertEqual(timing["branches"]["R"]["active_duration_ms"], 3000)
        self.assertEqual(timing["run"]["wall_time_ms"], 1001)

    def test_incomplete_metrics_are_null_and_equal_ties_are_lexical(self):
        for branch_id in ("B", "A"):
            self._node(branch_id, "2026-01-01T00:00:01Z", "2026-01-01T00:00:03Z")
            self._attempt(branch_id, 1, "2026-01-01T00:00:01Z", "2026-01-01T00:00:03Z")
        tied = compute_timing(self.connection, {
            "run_id": "RUN", "status": "complete", "started_at": "2026-01-01T00:00:00Z",
            "finished_at": "2026-01-01T00:00:04Z",
        })["stages"][0]
        self.assertEqual(tied["slowest_branch"]["branch_id"], "A")
        self.assertEqual(tied["critical_path"]["branch_ids"], ["A"])

        self.connection.execute("DELETE FROM branch_attempts")
        self.connection.execute("DELETE FROM nodes")
        self.connection.execute(
            "INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            ("RUNNING", "RUN", "running", "role", "delivery", 0, "running", 0, 1, "{}",
             "2026-01-01T00:00:01Z", None),
        )
        self.connection.execute(
            "INSERT INTO branch_attempts VALUES(?,?,?,?,?,?,?,?)",
            ("RUN", "RUNNING", 1, "attempt", "a" * 64, "2026-01-01T00:00:01Z", None, None),
        )
        incomplete = compute_timing(self.connection, {
            "run_id": "RUN", "status": "active", "started_at": "2026-01-01T00:00:00Z",
            "finished_at": None,
        })
        branch = incomplete["branches"]["RUNNING"]
        self.assertFalse(branch["timing_complete"])
        self.assertIsNone(branch["wall_time_ms"])
        self.assertIsNone(branch["active_duration_ms"])
        self.assertIsNone(incomplete["overall"]["overlap_time_ms"])
        self.assertIsNone(incomplete["overall"]["slowest_branch"])
        self.assertIsNone(incomplete["overall"]["critical_path"])


class _StubCursor:
    def __init__(self, rows=None, one=None):
        self._rows = rows or []
        self._one = one

    def fetchone(self):
        return self._one

    def fetchall(self):
        return list(self._rows)

    def __iter__(self):
        return iter(self._rows)


class _StatusConnection:
    """Minimal read-only stand-in exposing only the queries _evidence_status issues."""

    def __init__(self, receipts):
        self._receipts = receipts

    def execute(self, sql, params=()):
        if sql.startswith("SELECT * FROM check_evidence"):
            return _StubCursor(rows=[
                {"check_id": check_id, "artifact_ref": ref}
                for check_id, ref, _ in self._receipts
            ])
        if "FROM artifacts" in sql:
            ref = params[0]
            receipt = next(item for _, item_ref, item in self._receipts if item_ref == ref)
            return _StubCursor(one=(json.dumps(receipt),))
        if "FROM nodes" in sql:
            return _StubCursor(rows=[])
        raise AssertionError("unexpected status query: " + sql)


class SourceCaptureScopeTests(unittest.TestCase):
    ROOTS = ["docs/"]
    OUTPUTS = [{
        "path": "docs/artifacts/report.json", "purpose": "review_report",
        "producer_node_key": "code_reviewer", "artifact_kind": "delivery_review",
    }]

    def _receipt(self, digest, roots=None, outputs=None, branch="B1", validity="valid"):
        fence = {"branch_id": branch, "attempt_id": "A1", "claim_digest": "c" * 64}
        return {
            "schema_version": 2, "outcome": "PASS", "validity": validity,
            "source": dict(fence), "executor": dict(fence),
            "coverage": {
                "roots": list(self.ROOTS if roots is None else roots),
                "outputs": [dict(item) for item in (self.OUTPUTS if outputs is None else outputs)],
                "activation_ref": "ledger:ACT#sha256=" + "d" * 64,
            },
            "before_source_digest": digest, "after_source_digest": digest,
        }

    def _policy(self, *check_ids):
        return {
            "denied_patterns": [],
            "required_checks": {
                check_id: {"argv": ["true"], "command_id": "cmd-" + check_id}
                for check_id in check_ids
            },
        }

    def _status(self, receipts, capture):
        connection = _StatusConnection(receipts)
        run = {
            "state_schema_version": 7, "run_id": "RUN-1",
            "policy_json": json.dumps(self._policy(*[check_id for check_id, _, _ in receipts])),
        }
        with patch.object(cli_module, "reservation_states", return_value={}), \
                patch.object(checks_module, "verify_check_fence") as fence, \
                patch.object(checks_module, "verify_generated_outputs"), \
                patch.object(checks_module, "current_review_binding", return_value=None), \
                patch.object(cli_module, "capture_evidence_source", side_effect=capture) as capture_mock:
            return cli_module._evidence_status(connection, run), fence, capture_mock

    def _snapshot(self, digest):
        return {"sha256": digest, "roots": list(self.ROOTS), "path_count": 1}

    def test_same_coverage_receipts_share_one_capture(self):
        digest = "a" * 64
        receipts = [
            ("check-a", "ref-a", self._receipt(digest)),
            ("check-b", "ref-b", self._receipt(digest)),
        ]
        status, _, capture_mock = self._status(receipts, lambda *args: self._snapshot(digest))
        self.assertEqual(["eligible", "eligible"],
                         [item["eligibility"] for item in status["checks"]])
        self.assertEqual(1, capture_mock.call_count)

    def test_different_coverage_never_aliases(self):
        digest = "a" * 64
        receipts = [
            ("check-a", "ref-a", self._receipt(digest)),
            ("check-b", "ref-b", self._receipt(digest, roots=["other/"])),
        ]
        status, _, capture_mock = self._status(receipts, lambda *args: self._snapshot(digest))
        self.assertEqual(["eligible", "eligible"],
                         [item["eligibility"] for item in status["checks"]])
        self.assertEqual(2, capture_mock.call_count)
        seen_roots = [call.args[3] for call in capture_mock.call_args_list]
        self.assertIn(self.ROOTS, seen_roots)
        self.assertIn(["other/"], seen_roots)

    def test_fence_and_validity_checks_rerun_per_receipt_despite_shared_capture(self):
        digest = "a" * 64
        receipts = [
            ("check-a", "ref-a", self._receipt(digest)),
            ("check-b", "ref-b", self._receipt(digest, branch="B2")),
            ("check-c", "ref-c", self._receipt(digest, validity="source_changed")),
        ]

        def fence(connection, run, value, **kwargs):
            if value["branch_id"] == "B2":
                raise StateError("ATTEMPT_FENCE_MISMATCH")

        connection = _StatusConnection(receipts)
        run = {
            "state_schema_version": 7, "run_id": "RUN-1",
            "policy_json": json.dumps(self._policy("check-a", "check-b", "check-c")),
        }
        with patch.object(cli_module, "reservation_states", return_value={}), \
                patch.object(checks_module, "verify_check_fence", side_effect=fence), \
                patch.object(checks_module, "verify_generated_outputs"), \
                patch.object(checks_module, "current_review_binding", return_value=None), \
                patch.object(cli_module, "capture_evidence_source",
                             return_value=self._snapshot(digest)) as capture_mock:
            status = cli_module._evidence_status(connection, run)
        self.assertEqual(["eligible", "ATTEMPT_FENCE_MISMATCH", "source_changed"],
                         [item["eligibility"] for item in status["checks"]])
        self.assertEqual(1, capture_mock.call_count)

    def test_default_eligibility_captures_fresh_without_scope(self):
        digest = "a" * 64
        receipt = self._receipt(digest)
        with patch.object(checks_module, "verify_check_fence"), \
                patch.object(checks_module, "verify_generated_outputs"), \
                patch.object(checks_module, "current_review_binding", return_value=None), \
                patch.object(checks_module, "capture_evidence_source",
                             return_value=self._snapshot(digest)) as capture_mock:
            first = receipt_eligibility(None, {}, {}, receipt)
            second = receipt_eligibility(None, {}, {}, receipt)
        self.assertEqual(("eligible", "eligible"), (first, second))
        self.assertEqual(2, capture_mock.call_count)

    def test_repeated_status_stays_fresh_after_real_source_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "docs").mkdir()
            target = repo / "docs" / "file.txt"
            target.write_text("first", encoding="utf-8")
            for arguments in [("init",), ("add", "."),
                              ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                               "commit", "-m", "fixture")]:
                subprocess.run(["git", *arguments], cwd=repo, check=True, capture_output=True)
            policy = {"denied_patterns": []}
            before = capture_source(repo, policy, ["docs/"])
            target.write_text("second", encoding="utf-8")
            after = capture_source(repo, policy, ["docs/"])
            self.assertNotEqual(before["sha256"], after["sha256"])
        receipts = [("check-a", "ref-a", self._receipt(before["sha256"]))]
        connection = _StatusConnection(receipts)
        run = {
            "state_schema_version": 7, "run_id": "RUN-1",
            "policy_json": json.dumps(self._policy("check-a")),
        }
        with patch.object(cli_module, "reservation_states", return_value={}), \
                patch.object(checks_module, "verify_check_fence"), \
                patch.object(checks_module, "verify_generated_outputs"), \
                patch.object(checks_module, "current_review_binding", return_value=None), \
                patch.object(cli_module, "capture_evidence_source",
                             side_effect=[self._snapshot(before["sha256"]),
                                          self._snapshot(after["sha256"])]) as capture_mock:
            first = cli_module._evidence_status(connection, run)
            second = cli_module._evidence_status(connection, run)
        self.assertEqual("eligible", first["checks"][0]["eligibility"])
        self.assertEqual("source_changed", second["checks"][0]["eligibility"])
        self.assertEqual(2, capture_mock.call_count)


class EvidenceStatusSharingTests(GraphCase):
    def test_command_status_shares_single_evidence_report_with_next_action(self):
        self.initialize()
        manifest = self.inbox_manifest({"schema_version": 1, "kind": "check_coverage", "checks": [
            {"check_id": "repo-check", "relevant_inputs": ["docs/"], "complete": True}]})
        self.graphctl("evidence", "enable", "--run-id", "RUN-1", "--contract-version", "2",
                      "--coverage-manifest", str(manifest), "--op-id", "enable")
        calls = []
        original = cli_module._evidence_status

        def spy(connection, run):
            result = original(connection, run)
            calls.append(result)
            return result

        with patch.object(cli_module, "_evidence_status", side_effect=spy):
            first = self.graphctl("status", "--run-id", "RUN-1")
        self.assertEqual(1, len(calls))
        self.assertIs(calls[0], first["evidence_lifecycle"])
        self.claim_raw()
        with patch.object(cli_module, "_evidence_status", side_effect=spy):
            second = self.graphctl("status", "--run-id", "RUN-1")
        self.assertEqual(2, len(calls))
        self.assertIs(calls[1], second["evidence_lifecycle"])
        self.assertIsNot(calls[0], calls[1])
        self.assertNotEqual(first["next_action"], second["next_action"])


if __name__ == "__main__":
    unittest.main()
