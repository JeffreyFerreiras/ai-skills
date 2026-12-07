"""Rebuild published candidates, verify frozen observations, and run the later stress cases."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from grade import scrub
from matrix import validate_matrix
from probe_sandbox import execute
from probes import probe
from run import HERE, SPEC, dump, git, sha, source_files


def replay():
    evidence = HERE / "evidence"
    cases = json.loads((evidence / "scorecard.json").read_text(encoding="utf-8"))["runs"]
    validate_matrix(cases, SPEC["conditions"], SPEC["tasks"], SPEC["replicates_per_task_and_condition"])
    packets = {row["id"]: row for row in map(json.loads, (evidence / "blind.jsonl").read_text(encoding="utf-8").splitlines())}
    files = source_files()
    rows = []
    for case in cases:
        packet = packets[case["id"]]
        diff = packet["diff"].encode()
        if sha(diff) != case["executed_diff_sha256"]:
            raise ValueError("Published diff differs from the executed candidate")
        task = SPEC["tasks"][case["task"]]
        with TemporaryDirectory(prefix="ablation-replay-") as directory:
            root = Path(directory)
            for name in task["editable"]:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(files[name])
            git(root, "apply", *("--include=" + name for name in task["editable"]), "-", input=diff)
            scores, artifacts = probe(case["task"], root, sandbox=execute, holdouts=True)
        official = {k: scores[k] for k in task["probes"]}
        observations = {k: artifacts[k] for k in task["probes"]}
        if official != case["probes"] or json.loads(scrub(json.dumps(observations))) != packet["built_artifacts"]:
            raise ValueError(f"Frozen scores or observations changed for {case['id']}")
        extra = {k: score for k, score in scores.items() if k not in official}
        rows.append({"id": case["id"], "task": case["task"], "executed_diff_sha256": sha(diff),
                     "registered_probes_passed": sum(official.values()), "holdouts": extra,
                     "observations": {k: artifacts[k] for k in extra}})
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    dump(args.output, replay())
