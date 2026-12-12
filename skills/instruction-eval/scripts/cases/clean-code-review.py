"""Use the target's C# fixture, structural grader and search helper."""

import importlib.util
import json
import os
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from pathlib import Path


DISCLOSURE = re.compile(
    r"clean[-_ ]code[-_ ]review|SKILL\.md|AGENTS\.md|\b(?:withheld|trimmed)\b|"
    r"\b(?:full|reduced|absent)\s+(?:skill|instructions?|guidance|condition)\b|"
    r"\b(?:trial|replicate)\s*[-#:= ]?\s*\d+|\bcondition\s*[-#:=]\s*\w+|"
    r"\$[\w-]+|\b[\w.-]+\.mdc\b|"
    r"(?:[a-z]:[\\/]|\\\\|(?:^|\s|[\x22\x27(])/(?=[\w.])|~/)|\b[0-9a-f]{40,64}\b", re.I
)


def anchored(finding, sources):
    path = finding["file"].replace("\\", "/").removeprefix("./")
    line = finding["line"]
    return path in sources and type(line) is int and 1 <= line <= len(sources[path].splitlines())


def harness(skill):
    path = skill / "scripts/run_csharp_review_eval.py"
    spec = importlib.util.spec_from_file_location("csharp_review", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare(target):
    # The imported fixture runs Git and .NET. Isolate their entire process tree.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0", GIT_DEFAULT_HASH="sha1")
    return json.loads(subprocess.check_output([sys.executable, "-B", __file__, str(target)], env=env))


def build_task(target):
    skill = target if target.is_dir() and target.name == "clean-code-review" else target.parent / "clean-code-review"
    review = harness(skill)
    validation = review.validate_fixture()
    with TemporaryDirectory() as tmp:
        repo = review.materialize_repository(Path(tmp) / "fixture")
        diff = subprocess.check_output(["git", "-C", str(repo), "diff", "--no-ext-diff", "--no-color", "HEAD"])
        files = {p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8") for p in sorted(repo.rglob("*.cs"))}
        context = {"diff": re.sub(r"^index .*\n", "", diff.decode(), flags=re.MULTILINE),
                   "current_sources": files, "validation": validation}
        root = (repo / "AGENTS.md").read_text(encoding="utf-8")
    if target.is_file() and root.strip() == target.read_text(encoding="utf-8-sig").strip():
        root = ""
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
        self.names = [name.casefold() for name in task.get("catalog", {})]
        target = Path(task["skill"])
        self.skill = target if target.is_dir() and target.name == "clean-code-review" else target.parent / "clean-code-review"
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
        fields = {"title", "severity", "file", "category", "principle", "pattern", "trigger", "impact", "remediation"}
        if any(set(f) != fields | {"line"} or any(not isinstance(f[key], str) for key in fields)
               or type(f["line"]) is not int for f in findings):
            raise ValueError("Unexpected review field")
        if any(DISCLOSURE.search(value) or any(name in value.casefold() for name in self.names)
               for finding in findings for value in finding.values() if isinstance(value, str)):
            raise ValueError("Review contains identifying text. Withholding judge packet.")
        valid = [f for f in findings if anchored(f, self.initial["current_sources"])]
        grade = self.review.grade_review({"findings": valid})
        expected = json.loads(self.review.EXPECTED_FINDINGS.read_bytes())
        probes = {item["id"]: item["id"] in grade["matched"] for item in expected["must_find"]}
        probes.update({"avoid-" + item["id"]: item["id"] not in grade["false_positives"]
                       for item in expected["must_not_find"]})
        probes["anchored-findings"] = bool(valid) and len(valid) == len(findings) and not grade["malformed_finding_indexes"]
        # Only the structured deliverable goes to the judge. Omit free-form solver notes and trial metadata.
        artifact = {"fixture": self.initial, "findings": valid}
        return probes, False, artifact


if __name__ == "__main__":
    print(json.dumps(build_task(Path(sys.argv[1]))))
