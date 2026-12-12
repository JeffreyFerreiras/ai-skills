"""Use the target's C# fixture, structural grader and search helper."""

import importlib.util
import json
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from pathlib import Path


def harness(skill):
    path = skill / "scripts/run_csharp_review_eval.py"
    spec = importlib.util.spec_from_file_location("csharp_review", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare(skill):
    review = harness(skill)
    validation = review.validate_fixture()
    with TemporaryDirectory() as tmp:
        repo = review.materialize_repository(Path(tmp) / "fixture")
        diff = subprocess.check_output(["git", "-C", str(repo), "diff", "--no-ext-diff", "--no-color", "HEAD"])
        files = {p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8") for p in sorted(repo.rglob("*.cs"))}
        context = {"diff": re.sub(r"^index .*\n", "", diff.decode(), flags=re.MULTILINE),
                   "current_sources": files, "validation": validation}
        root = (repo / "AGENTS.md").read_text(encoding="utf-8")
    prompt = review.REVIEW_PROMPT.read_text(encoding="utf-8").replace("Use $clean-code-review to review", "Review")
    return {
        "root": root, "prompt": prompt + "\n" + json.dumps(context, sort_keys=True),
        "trim": "## SOLID Principle Check",
        "schema": json.loads(review.OUTPUT_SCHEMA.read_bytes()), "context": context,
        "criteria": [
            "The review explains the observed contract failure with a correct caller, input and consequence.",
            "Each design finding identifies a demonstrable cost in the supplied change and a feasible remedy. "
            "Fail if there are no design findings or if a proposed redesign is purely speculative.",
        ],
        "tools": [{"type": "function", "name": "search_review_graph", "deferLoading": False,
                   "description": "Search the review graph for an observed design pressure or principle.",
                   "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}},
                                   "required": ["query"], "additionalProperties": False}}],
    }


class Trial:
    def __init__(self, directory, task):
        self.initial = task["context"]
        self.skill = Path(task["skill"])
        self.review = harness(self.skill)

    def call(self, name, args):
        if name != "search_review_graph" or not 0 < len(args["query"]) <= 300:
            raise ValueError("Invalid graph query")
        return subprocess.check_output(
            [sys.executable, "-B", str(self.skill / "scripts/search_review_graph.py"),
             "--depth", "1", "--max-nodes", "8", "--json", "--", args["query"]],
            timeout=30, stderr=subprocess.PIPE,
        ).decode()

    def finish(self, answer):
        findings = json.loads(answer)["findings"]
        grade = self.review.grade_review({"findings": findings})
        expected = json.loads(self.review.EXPECTED_FINDINGS.read_bytes())
        probes = {item["id"]: item["id"] in grade["matched"] for item in expected["must_find"]}
        probes.update({"avoid-" + item["id"]: item["id"] not in grade["false_positives"]
                       for item in expected["must_not_find"]})
        probes["anchored-findings"] = bool(findings) and not grade["malformed_finding_indexes"]
        # Only the structured deliverable goes to the judge. Omit free-form solver notes and trial metadata.
        artifact = {"fixture": self.initial, "findings": findings}
        return probes, False, artifact
