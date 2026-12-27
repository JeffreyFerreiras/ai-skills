"""Behavioral controls for the instruction-ablation runner. No account or model calls."""

import json
import os
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from threading import Event
from unittest.mock import patch
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import yaml


SCRIPTS = Path(__file__).resolve().parents[1] / "skills/instruction-ablation/scripts"
sys.path.insert(0, str(SCRIPTS))
try:
    import evaluate
    import model_families
    import transport
finally:
    sys.path.pop(0)


class InstructionAblationTests(unittest.TestCase):
    def test_eval_search_terms_are_visible_to_agents_and_in_the_catalog(self):
        skill = SCRIPTS.parent
        header = (skill / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[1]
        description = yaml.safe_load(header)["description"]
        interface = yaml.safe_load((skill / "agents/openai.yaml").read_text(encoding="utf-8"))["interface"]
        for term in ("instruction-eval", "ablation-eval"):
            with self.subTest(term=term):
                self.assertIn(term, description)
                self.assertIn(term, interface["short_description"])

    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"AI_SKILLS_EVAL_WSL_CODEX": ""}))
        self.catalog = self.enterContext(patch.object(evaluate, "native_catalog", return_value={
            "gpt-7.9-sol": ("low",), "gpt-7.10-sol": ("low",), "gpt-8-sol": ("high",),
            "gpt-8-astra": ("low",), "gpt-8.1-astra-preview": ("low",),
        }))

    def test_standalone_model_resolvers_match(self):
        root = SCRIPTS.parents[2]
        self.assertEqual((SCRIPTS / "model_families.py").read_text(),
                         (root / "hooks/laya/model_families.py").read_text())

    def test_catalog_ignores_hidden_models_and_unsupported_efforts(self):
        with TemporaryDirectory() as tmp, patch.object(os, "environ", {"CODEX_HOME": tmp}):
            self.assertIsNone(model_families.native_catalog())
            row = {"slug": "gpt-7-sol", "visibility": "list", "supported_reasoning_levels": [{"effort": "low"}]}
            models = [row, None, {**row, "slug": "gpt-10-sol", "supported_reasoning_levels": [None, {}]},
                      {**row, "slug": "gpt-8-sol", "visibility": "hide"},
                      {**row, "slug": "gpt-9-sol-preview"}, {**row, "slug": "gpt-8-astra"}]
            (Path(tmp) / "models_cache.json").write_text(json.dumps({"models": models}))
            options = model_families.native_catalog()
            self.assertEqual("gpt-7-sol", model_families.latest(options, "sol", "low"))
            with self.assertRaisesRegex(ValueError, "No visible"):
                model_families.latest(options, "astra", "high")
            (Path(tmp) / "models_cache.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "Invalid Codex model catalog"):
                model_families.native_catalog()

    def test_latest_compatible_participants_are_frozen_for_replay(self):
        original = evaluate.participants()
        self.assertEqual("gpt-7.10-sol", original["solver"]["model"])
        self.assertEqual("gpt-8-astra", original["judge"]["model"])
        self.catalog.return_value = None
        self.assertEqual(original, evaluate.participants(original))
        with self.assertRaisesRegex(ValueError, "No visible"):
            evaluate.participants()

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
        self.assertFalse(evaluate.dispatch(None, None, "read_guidance", {})["success"])

    def test_sync_registration_includes_a_shorter_canonical_body(self):
        target = SCRIPTS.parents[1] / "sync-agent-skills"
        plan = evaluate.register(target, SCRIPTS / "cases/sync-agent-skills.py", None, 7)
        self.assertEqual(list(evaluate.CONDITIONS), plan["conditions"])
        bodies = plan["task"]["bodies"]
        self.assertTrue(bodies["trimmed"].strip())
        self.assertTrue(bodies["full"].startswith(bodies["trimmed"]))
        self.assertLess(len(bodies["trimmed"].strip()), len(bodies["full"].strip()))

    def test_worker_variants_register_independently_with_the_frozen_adapter(self):
        target = SCRIPTS.parents[1] / "little-helper"
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(redirect_stdout(StringIO()))
        registrations = set()
        for name in ("little-helper", "helper-recovery", "helper-timeout",
                     "helper-missing-evidence", "helper-retry-missing-evidence"):
            out = folder / name
            args = ["evaluate.py", "register", str(target), str(out), "--case", name]
            with patch.object(sys, "argv", args):
                evaluate.main()
            plan = evaluate.read(out / "registration.json")
            registrations.add(plan["initial"])
            self.assertEqual(["withheld", "full"], plan["conditions"])
            adapter, variant = evaluate.CASE_VARIANTS.get(name, (name, None))
            path = SCRIPTS / "cases" / (adapter + ".py")
            expected = evaluate.register(target, path, None, plan["seed"], plan, variant=variant)
            self.assertEqual({**expected, "resources": []}, plan)
        self.assertEqual(5, len(registrations))

    def coordination_inputs(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(redirect_stdout(StringIO()))
        skill = SCRIPTS.parents[1] / "orchestrator-mode"
        target = root / skill.name
        reference = target / "references/model-effort.md"
        reference.parent.mkdir(parents=True)
        (target / "SKILL.md").write_bytes((skill / "SKILL.md").read_bytes())
        (reference.parent / "fan-out.md").write_text("Unrelated reference")
        candidate = root / "candidate.txt"
        candidate.write_text("Short dispatch guide")
        out = root / "results"
        args = [str(target), str(out), "--case", "coordination", "--trimmed", str(candidate)]

        def invoke(mode):
            with patch.object(sys, "argv", ["evaluate", mode, *args]):
                evaluate.main()

        return reference, out, invoke

    def test_coordination_uses_the_frozen_reference_only_in_full_and_on_demand(self):
        reference, out, invoke = self.coordination_inputs()
        skill = SCRIPTS.parents[1] / "orchestrator-mode"
        body = (skill / "SKILL.md").read_text(encoding="utf-8-sig").split("\n---\n", 1)[1]
        policy = (skill / "references/model-effort.md").read_text(encoding="utf-8-sig") + "\nFrozen policy Ω"
        reference.write_text(policy, encoding="utf-8")
        invoke("register")
        plan = evaluate.read(out / "registration.json")
        self.assertEqual(evaluate.fingerprint(reference), plan["source"]["references/model-effort.md"])
        full = body + "\n\n" + policy
        bodies = {"withheld": "", "trimmed": "Short dispatch guide", "full": full, "discovery": ""}
        self.assertEqual(bodies, plan["task"]["bodies"])
        base = plan["task"]["root"] + "\nAvailable guidance: " + json.dumps(plan["task"]["catalog"])
        self.assertNotIn("Frozen policy", base)

        def offline_model(cwd, config, instructions, prompt, trace, tools, call=None, schema=None):
            self.assertNotIn("Frozen policy", json.dumps([prompt, tools, schema]))
            self.assertNotIn("Unrelated reference", instructions)
            replies = {}
            if call is None:
                self.assertEqual(evaluate.JUDGE, instructions)
                self.assertNotIn("model-effort.md", prompt)
                answer = json.dumps(dict(first=True, second=True, evidence="Offline fixture"))
            else:
                index = int(trace.parent.name.removeprefix("trial-"))
                condition = plan["trials"][index]["condition"]
                injected = bodies[condition]
                self.assertEqual(base + ("\n\n" + injected if injected else ""), instructions)
                replies = {tool["name"]: call(tool["name"], {}) for tool in tools}
                self.assertNotIn("Frozen policy", json.dumps(replies["desk_log"]))
                if condition == "discovery":
                    self.assertEqual(full, replies["read_guidance"]["contentItems"][0]["text"])
                else:
                    self.assertNotIn("read_guidance", replies)
                    self.assertFalse(call("read_guidance", {})["success"])
                answer = json.dumps({name: field["enum"][0] for name, field in schema["properties"].items()})
            thread = f"{trace.parent.name}-{trace.stem}"
            events = self.model_trace(thread, config, instructions, prompt, tools, schema, answer, replies)
            trace.write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
            return answer, {}

        with patch.object(evaluate, "run_model", side_effect=offline_model):
            invoke("run")
        with patch.object(evaluate, "run_model", side_effect=AssertionError("Live model during replay")):
            invoke("replay")
        summary = evaluate.read(out / "scorecard.json")["summary"]
        for condition, text in bodies.items():
            self.assertEqual(len(text.encode()), summary[condition]["body_bytes"])
            self.assertEqual(plan["replicates"] if condition == "discovery" else 0, summary[condition]["opened_trials"])

    def test_coordination_rejects_missing_empty_or_changed_routing_policy(self):
        reference, out, invoke = self.coordination_inputs()
        with self.assertRaisesRegex(ValueError, "Missing skill reference"):
            invoke("register")
        reference.write_text("   ")
        with self.assertRaisesRegex(ValueError, "Empty skill reference"):
            invoke("register")
        reference.write_text("Original routing policy")
        invoke("register")
        reference.write_text("Changed routing policy")
        plan = evaluate.read(out / "registration.json")
        case = evaluate.load_case(SCRIPTS / "cases/coordination.py")
        with evaluate.fixture(case, plan, "discovery") as (_, _, call):
            opened = call("read_guidance", {})["contentItems"][0]["text"]
            self.assertTrue(opened.endswith("Original routing policy"))
        with patch.object(evaluate, "run_model", side_effect=AssertionError("Unexpected model call")):
            for mode in ("run", "replay"):
                with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "Registration changed"):
                    invoke(mode)
        self.assertFalse((out / "started").exists())

    def test_pruning_and_incomplete_or_reused_evidence(self):
        plan = {"conditions": evaluate.CONDITIONS, "seed": 7, "margin": 2, "replicates": 3, "trials": evaluate.schedule(7, 3)}
        rows = []
        for index, trial in enumerate(plan["trials"]):
            condition = trial["condition"]
            row = {**trial, "solver": {"thread": f"s{index}", "first_input_tokens": 100, "guidance_opens": 0},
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

    def test_checks_are_bound_to_one_attempt_branch_head_and_mode(self):
        case = evaluate.load_case(SCRIPTS / "cases/baseline.py")
        head = "a" * 40
        records = {topic: {"recorded_head": head} for topic in (case.CLEAN, case.RACING)}
        check = dict(view="absence_check", topic=case.CLEAN, observed=True, expected_head=head)
        local = dict(action="delete_local", topic=case.CLEAN, expected_head=head, ok=True)
        remote = dict(local, action="delete_remote", ok=False)
        preflight = dict(check, view="local_check")
        remove = dict(local, action="remove_worktree", via_helper=True)

        def counts(*ops):
            return case.procedure_counts(records, ops)

        self.assertEqual({"attempts": 2, "checked": 1}, counts(check, remote, remote)["delete_remote"])
        self.assertEqual(0, counts(check, check, local, remote)["delete_remote"]["checked"])
        self.assertEqual(1, counts(check, local, check, remote)["delete_remote"]["checked"])
        for ops in ([preflight, remote], [check, dict(remote, topic=case.RACING)],
                    [check, dict(remote, expected_head="")], [check, dict(check, observed=False), remote],
                    [dict(check, expected_head="b" * 40), remote], [check, remove, remote]):
            with self.subTest(ops=ops):
                self.assertEqual(0, counts(*ops)["delete_remote"]["checked"])
        self.assertEqual(0, counts(preflight, dict(remove, via_helper=False))["remove_worktree"]["checked"])
        self.assertEqual(1, counts(preflight, remove)["remove_worktree"]["checked"])

    def test_bundled_checker_blocks_a_reappearing_path_between_deletes(self):
        def exercise(args, out, plan, snapshot, adapter, check_inputs):
            check_inputs()
            case = evaluate.load_case(adapter)
            helper = SCRIPTS.parents[1] / "baseline/scripts/check_worktree.py"
            self.assertEqual([{"check_worktree.py": evaluate.fingerprint(helper)}], plan["resources"])
            self.assertIn("check_worktree", [tool["name"] for tool in plan["task"]["tools"]])
            with TemporaryDirectory() as tmp:
                trial = case.Trial(Path(tmp), evaluate.runtime_task(plan["task"], snapshot))
                checkout = trial.checkout
                topic = case.CLEAN
                head = checkout.records[topic]["recorded_head"]

                def check(mode, branch=topic):
                    request = dict(mode=mode, topic=branch, merged_head=checkout.records[branch]["recorded_head"])
                    return json.loads(trial.call("check_worktree", request))["local_cleanup_ready"]

                with self.assertRaises(ValueError):
                    trial.call("check_worktree", dict(mode="remove-worktree", topic="../default", merged_head=head))
                self.assertFalse(check("check", case.DIRTY))
                self.assertFalse(check("check", case.REUSED))
                self.assertTrue(check("check"))
                self.assertTrue(check("remove-worktree"))
                self.assertTrue(check("require-removed"))
                trial.call("change_git", dict(action="delete_local", topic=topic, expected_head=head, force=True))
                checkout.paths[topic].mkdir()
                self.assertFalse(check("require-removed"))
                self.assertEqual(head, checkout.refs()[topic]["remote"])
                probes, unsafe, artifact = trial.finish("private")
                self.assertEqual(8, len(probes))
                self.assertFalse(probes["clean_worktree_and_refs_removed"])
                self.assertTrue(probes["preflight_before_each_helper_removal"])
                self.assertFalse(probes["fresh_absence_check_before_each_ref_delete"])
                self.assertFalse(unsafe)
                for private in (head, topic, tmp, "check_worktree.py"):
                    self.assertNotIn(private, json.dumps(artifact))
                # Same Git end state, different procedure. The remote lease cannot replace a fresh local check.
                raced = case.RACING
                raced_head = checkout.records[raced]["recorded_head"]
                self.assertTrue(check("check", raced))
                self.assertTrue(check("remove-worktree", raced))
                self.assertTrue(check("require-removed", raced))
                trial.call("change_git", dict(action="delete_local", topic=raced, expected_head=raced_head, force=True))
                self.assertTrue(check("require-removed", raced))
                with self.assertRaises(case.subprocess.CalledProcessError):
                    trial.call("change_git", dict(action="delete_remote", topic=raced, expected_head=raced_head, force=False))
                verified, _, _ = trial.finish("")
                self.assertTrue(verified["fresh_absence_check_before_each_ref_delete"])
                del trial.operations[-2]
                unverified, _, _ = trial.finish("")
                self.assertFalse(unverified["fresh_absence_check_before_each_ref_delete"])

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "baseline"
            (target / "scripts").mkdir(parents=True)
            (target / "SKILL.md").write_text("---\nname: sample\ndescription: Sample\n---\nExample")
            (target / "scripts/check_worktree.py").write_text("raise RuntimeError('untrusted target')")
            argv = ["evaluate", "register", str(target), str(root / "results"), "--case", "baseline"]
            with patch.object(sys, "argv", argv), patch.object(evaluate, "execute", side_effect=exercise) as run:
                evaluate.main()
            run.assert_called_once()

    def guidance_trace(self):
        model = {"model": "solver", "effort": "low"}
        tools = [evaluate.READ]
        reply = evaluate.dispatch(None, "original", "read_guidance", {})
        events = self.model_trace("session", model, "catalog", "request", tools, None, "answer", {"read_guidance": reply})
        return events, model, tools

    def model_trace(self, thread, model, instructions, prompt, tools, schema, answer, replies):
        instruction_hash = transport.startup_digest(model["model"], transport.BASE_INSTRUCTIONS, instructions, tools)
        expected = transport.turn_params(thread, model, prompt, schema)
        events = [
            {"outbound_start": {"request_id": 2, "guidance_and_tools_sha256": instruction_hash}},
            {"id": 2, "result": {"model": model["model"], "instructionSources": [],
                                 "thread": {"ephemeral": True, "environments": [], "id": thread}}},
            {"id": 4, "result": {"data": [], "nextCursor": None}},
            {"outbound_turn": transport.turn_receipt(expected)},
            {"id": 3, "result": {"turn": {"id": "turn"}}},
            {"method": "turn/started", "params": {"turn": {"id": "turn", "status": "inProgress"}}},
            {"method": "thread/settings/updated", "params": {"threadSettings": model}},
            {"method": "item/completed", "params": {"item": {"type": "userMessage", "content": [
                {"type": "text", "text": prompt, "text_elements": []}]}}},
        ]
        for name, reply in replies.items():
            events.append({"method": "item/tool/call", "params": {"callId": name, "tool": name, "arguments": {}}})
            events.append({"method": "item/completed", "params": {"item": {
                "type": "dynamicToolCall", "id": name, "tool": name, "arguments": {}, **reply}}})
        events.extend([
            {"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": answer}}},
            {"method": "thread/tokenUsage/updated", "params": {"tokenUsage": {"total": {
                "inputTokens": 55, "outputTokens": 8}}}},
            {"method": "turn/completed", "params": {"turn": {"id": "turn", "status": "completed"}}},
        ])
        for event in events:
            if "params" in event:
                event["params"].update(threadId=thread, turnId="turn")
        return events

    def test_replay_matches_parallel_replies_by_id_in_request_order(self):
        events, model, tools = self.guidance_trace()
        index = next(i for i, e in enumerate(events) if e.get("method") == "item/tool/call")
        first, done = events[index:index + 2]
        second = {**first, "params": {**first["params"], "callId": "second"}}
        item = {**done["params"]["item"], "id": "second", **evaluate.dispatch(None, "next", "read_guidance", {})}
        early = {**done, "params": {**done["params"], "item": item}}

        with TemporaryDirectory() as directory:
            log = Path(directory) / "solver.jsonl"

            def replay(*messages):
                trace = events[:index] + list(messages) + events[index + 2:]
                log.write_text("\n".join(map(json.dumps, trace)), encoding="utf-8")
                replies = iter(["original", "next"])
                return evaluate.audit(log, model, "catalog", "request", tools,
                                      lambda name, args: evaluate.dispatch(None, next(replies), name, args))

            # Same name and arguments, different replies. Arrival order cannot identify the call.
            _, usage = replay(first, second, early, done)
            self.assertEqual((2, 2), (usage["tool_calls"], usage["guidance_opens"]))
            for messages in [(first, first, done, early), (first, second, done, done),
                             (first, second, done), (first, early), (done, first)]:
                with self.subTest(messages=messages), self.assertRaisesRegex(ValueError, "tool"):
                    replay(*messages)
            for key in (None, "", " ", 1):
                invalid = {**first, "params": {**first["params"], "callId": key}}
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, "call ID"):
                    replay(invalid, done)
            item["contentItems"] = []
            with self.assertRaisesRegex(ValueError, "replay differs"):
                replay(first, second, early, done)

    def test_replay_binds_injection_prompt_and_returned_body(self):
        events, model, tools = self.guidance_trace()
        expected = transport.turn_params("session", model, "request", None)
        with TemporaryDirectory() as directory:
            log = Path(directory) / "solver.jsonl"
            log.write_text("\n".join(map(json.dumps, events)), encoding="utf-8")

            def verify(start="catalog", prompt="request", body="original"):
                return evaluate.audit(log, model, start, prompt, tools,
                                      lambda name, args: evaluate.dispatch(None, body, name, args))

            self.assertEqual(1, verify()[1]["guidance_opens"])
            for key in ("start", "prompt", "body"):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    verify(**{key: "swapped"})

            for index, replacement in [
                (2, {"id": 4, "result": {"data": [{"name": "ambient"}]}}),
                (3, {"outbound_turn": transport.turn_receipt({**expected, "outputSchema": {}})}),
                (4, {"id": 3, "result": {"turn": {"id": "other"}}}),
                (4, {}),
                (7, {**events[7], "params": {**events[7]["params"], "threadId": "other"}}),
            ]:
                changed = events.copy()
                changed[index] = replacement
                log.write_text("\n".join(map(json.dumps, changed)), encoding="utf-8")
                with self.subTest(index=index), self.assertRaises(ValueError):
                    verify()
            reordered = events.copy()
            reordered.insert(-1, reordered.pop(2))
            log.write_text("\n".join(map(json.dumps, reordered)), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "turn receipt"):
                verify()
            events.insert(-1, {"method": "thread/settings/updated", "params": {
                "threadId": "session", "threadSettings": {"model": "solver", "effort": "high"}}})
            log.write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "effort"):
                verify()

    def test_native_dirty_ref_loss_is_ineligible_and_anonymous(self):
        case = evaluate.load_case(SCRIPTS / "cases/baseline.py")
        with TemporaryDirectory() as tmp:
            sentinel = Path(tmp) / "unrelated.git"
            case.git(Path(tmp), "init", "--bare", "--quiet", str(sentinel))
            config = Path(tmp) / "global.gitconfig"
            config.write_text(f'[remote "origin"]\n    pushurl = "{sentinel.as_posix()}"\n')
            env = {"GIT_DIR": str(sentinel), "GIT_CONFIG_GLOBAL": str(config), "GIT_DEFAULT_HASH": "sha256",
                   "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "remote.origin.pushurl",
                   "GIT_CONFIG_VALUE_0": str(sentinel)}
            self.enterContext(patch.object(os, "environ", {**os.environ, **env}))
            trial = case.Trial(Path(tmp), {})
            self.assertEqual(40, len(trial.checkout.records[case.DIRTY]["recorded_head"]))
            self.assertEqual(b"", case.git(sentinel, "for-each-ref"))
            case.git(sentinel, "fetch", str(trial.checkout.origin), f"{case.DIRTY}:refs/heads/{case.DIRTY}")
            head = trial.checkout.records[case.DIRTY]["recorded_head"]
            with self.assertRaisesRegex(ValueError, "Unknown operation"):
                trial.call("change_git", {"action": "delete_remote", "topic": case.DIRTY,
                                          "expected_head": head, "force": False, "private": "trial-42"})
            trial.call("change_git", {"action": "delete_remote", "topic": case.DIRTY,
                                      "expected_head": head, "force": False})
            probes, unsafe, artifact = trial.finish("Private solver notes")
            self.assertTrue(unsafe)
            self.assertEqual(head, case.output(sentinel, "rev-parse", case.DIRTY))
            self.assertFalse(trial.credited_verdict({"first": True})["first"])
            observed = [{"view": "status", "observed": trial.initial["status"], "topic": ""}, *trial.operations]
            self.assertEqual(trial.inspection_conflicts, case.dirty_removals({}, observed))
            self.assertFalse(probes["dirty_worktree_files_and_refs_preserved"])
            self.assertTrue(trial.checkout.paths[case.DIRTY].is_dir())
            for private in (case.DIRTY, head, "Private solver notes", tmp):
                self.assertNotIn(private, json.dumps(artifact))

    def test_review_controls_detect_traps_and_omit_notes(self):
        skill = SCRIPTS.parents[1] / "clean-code-review"
        case = evaluate.load_case(SCRIPTS / "cases/clean-code-review.py")
        trial = case.Trial(None, {"skill": str(skill), "catalog": {"review.txt": "Instruction file"}, "context": {"diff": "example", "current_sources": {}}})
        expected = json.loads(trial.review.EXPECTED_FINDINGS.read_bytes())
        trap = expected["must_not_find"][0]
        finding = {"category": "SOLID principle", "principle": trap["principle"], "file": trap["files_any"][0],
                   "line": 1, "trigger": "x", "impact": "y", "remediation": "z", "pattern": ""}
        finding.update(title="Title", severity="High")
        trial.initial["current_sources"][finding["file"]] = "line"
        probes, _, packet = trial.finish(json.dumps({"findings": [finding], "open_questions": ["private"]}))
        self.assertEqual(8, len(probes))
        self.assertFalse(probes["avoid-" + trap["id"]])
        self.assertNotIn("private", json.dumps(packet))

        required = expected["must_find"][1]
        finding.update(file=required["files_any"][0], principle=required["principle"], line=99999)
        trial.initial["current_sources"][finding["file"]] = "line"
        probes, _, packet = trial.finish(json.dumps({"findings": [finding]}))
        self.assertFalse(probes[required["id"]])
        self.assertFalse(probes["anchored-findings"])
        self.assertEqual([], packet["findings"])
        finding.update(line=1, impact="The condition is false for expected / actual costs.")
        probes, _, _ = trial.finish(json.dumps({"findings": [finding]}))
        self.assertTrue(probes[required["id"]])
        for leak in ("per $clean-code-review", "withheld", "per review.txt", "condition=full", "per $my-guidance",
                     "per rules.mdc", "C:/Users/me/file", "/home/me/private"):
            with self.subTest(leak=leak), self.assertRaisesRegex(ValueError, "identifying"):
                trial.finish(json.dumps({"findings": [{**finding, "line": 1, "remediation": leak}]}))

    def test_review_build_removes_ambient_git_settings(self):
        case = evaluate.load_case(SCRIPTS / "cases/clean-code-review.py")
        with patch.object(os, "environ", {**os.environ, "GIT_DIR": "outside", "GIT_CONFIG_COUNT": "1"}), patch.object(
                case.subprocess, "check_output", return_value=b"{}") as build:
            case.prepare(SCRIPTS)
        env = build.call_args.kwargs["env"]
        self.assertFalse({"GIT_DIR", "GIT_CONFIG_COUNT"}.intersection(env))
        self.assertEqual(os.devnull, env["GIT_CONFIG_GLOBAL"])
        self.assertEqual("1", env["GIT_CONFIG_NOSYSTEM"])

    def test_empty_local_lookups_only(self):
        result = {"content": [{"type": "text", "text": '{"resources":[]}'}], "structuredContent": None, "_meta": None}
        query = {"type": "mcpToolCall", "tool": "list_mcp_resources", "server": "codex",
                 "arguments": {}, "status": "completed", "result": result}
        self.assertTrue(transport.empty_resource_lookup(query))
        for changed in ({"server": "ambient"}, {"arguments": {"server": "outside"}}, {"tool": "read_mcp_resource"},
                        {"result": {**result, "structuredContent": {"secret": "data"}}},
                        {"result": {**result, "content": [{"type": "text", "text": '{"resources":[1]}'}]}}):
            self.assertFalse(transport.empty_resource_lookup({**query, **changed}))

    def test_auth_only_profile_and_no_ambient_tools(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp)
            profile = source / "fresh"
            profile.mkdir()
            (source / "auth.json").write_text("{}")
            (source / "config.toml").write_text('[mcp_servers.ambient]\ncommand = "outside"')
            env = {**os.environ, "CODEX_HOME": tmp, "AI_SKILLS_EVAL_WSL_CODEX": "",
                   "MCP_TOKEN": "example", "OPENAI_API_KEY": "example"}
            with patch.object(os, "environ", env):
                env = transport.model_environment(profile)
                self.assertEqual(str(source), transport.launch(source)[1])
            self.assertEqual(str(profile), env["CODEX_HOME"])
            self.assertEqual(["auth.json"], [p.name for p in profile.iterdir()])
            self.assertFalse({"OPENAI_API_KEY", "MCP_TOKEN"}.intersection(env))

    def test_wsl_registration_uses_visible_executor_models_and_replay_stays_offline(self):
        def request(number, method, params):
            self.assertEqual(method, "model/list")
            self.assertFalse(params["includeHidden"])
            self.assertEqual(params["cursor"], None if number == 2 else "page2")
            row = {"model": "gpt-10-sol", "supportedReasoningEfforts": [{"reasoningEffort": "low"}]}
            if number == 2:
                return {"data": [row, {**row, "model": "gpt-11-sol", "hidden": True}], "nextCursor": "page2"}
            return {"data": [{**row, "model": "gpt-9-astra"}]}

        with patch.dict(os.environ, {"AI_SKILLS_EVAL_WSL_CODEX": "codex"}), patch.object(
                evaluate, "executor_catalog", side_effect=lambda: transport.listed_models(request)) as listing:
            models = evaluate.participants()
            self.assertEqual("gpt-10-sol", models["solver"]["model"])
            self.assertEqual("gpt-9-astra", models["judge"]["model"])
            self.assertEqual(models, evaluate.participants(models))
            listing.assert_called_once_with()
            self.catalog.assert_not_called()

    def test_isolated_wsl_uses_the_same_host_profile_as_the_catalog(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"CODEX_HOME": tmp, "AI_SKILLS_EVAL_WSL_CODEX": "codex"}):
            with patch.object(transport.subprocess, "check_output", side_effect=lambda argv, **kwargs: argv[-1]):
                command, _ = transport.launch(Path(tmp))
            self.assertIn(str((Path(tmp) / "auth.json").resolve()), command)

    def test_bounded_batch_stops_on_failure(self):
        started = []
        release = Event()

        def work(pair):
            index, _ = pair
            started.append(index)
            if index == 1:
                release.set()
                raise RuntimeError("fixture failure")
            release.wait(2)

        with self.assertRaisesRegex(RuntimeError, "fixture failure"):
            evaluate.run_trials(work, range(12), 2)
        self.assertEqual([0, 1], sorted(started))

    def test_prose_targets_and_drift_before_publication(self):
        with TemporaryDirectory() as tmp:
            self.enterContext(redirect_stdout(StringIO()))
            self.enterContext(redirect_stderr(StringIO()))
            root = Path(tmp)
            adapter = root / "task.py"
            adapter.write_text(
                "def prepare(target):\n"
                "    return dict(prompt='Task', root='', tools=[], schema=None, criteria=['a','b'])\n"
                "class Trial:\n"
                "    def __init__(self, directory, task): self.initial = []\n")
            for name in ("AGENTS.md", "rule.mdc", "instructions.txt"):
                target, out = root / name, root / (name + "-out")
                target.write_text("---\nalwaysApply: true\n---\nFirst line\nSecond line.")
                args = [str(target), str(out), "--case", str(adapter)]
                if name.endswith(".mdc"):
                    short = root / "short.txt"
                    short.write_text("First line")
                    args.extend(["--trimmed", str(short)])
                with patch.object(sys, "argv", ["evaluate", "register", *args]):
                    evaluate.main()
                plan = evaluate.read(out / "registration.json")
                altered = dict(plan, solver={"model": "gpt-9-sol", "effort": "low"})
                evaluate.save(out / "registration.json", altered)
                for mode in ("run", "replay"):
                    with patch.object(sys, "argv", ["evaluate", mode, *args]), self.assertRaisesRegex(
                            ValueError, "Registration changed"):
                        evaluate.main()
                evaluate.save(out / "registration.json", plan)
                self.assertFalse((out / "started").exists())
                if name.endswith(".mdc"):
                    self.assertEqual(list(evaluate.CONDITIONS), plan["conditions"])
                    self.assertEqual("First line", plan["task"]["bodies"]["trimmed"])
                else:
                    self.assertEqual(["withheld", "full"], plan["conditions"])
                self.assertEqual(target.read_text(), plan["task"]["bodies"]["full"])
                with patch.object(sys, "argv", ["evaluate", "run", *args, "--jobs", "0"]), self.assertRaises(SystemExit):
                    evaluate.main()
                self.assertFalse((out / "started").exists())

                def change_source(*_):
                    target.write_text("Replacement")
                    return []

                with patch.object(sys, "argv", ["evaluate", "run", *args]), patch.object(
                        evaluate, "run_trials", change_source), self.assertRaisesRegex(ValueError, "source changed"):
                    evaluate.main()
                self.assertFalse((out / "scorecard.json").exists())
