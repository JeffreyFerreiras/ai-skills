"""Verify transcript receipts and export the reproducible, anonymized evidence."""

import argparse
import csv
import json
from pathlib import Path
import statistics

from grade import scorecard
from run import dump, sha, source_files
from trial_receipts import read_jsonl


def supporting_files(output):
    with (output / "supporting-files.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["path", "bytes", "sha256", "purpose"])
        for path, blob in sorted(source_files().items()):
            name = path.rsplit("/", 1)[-1]
            if name.endswith("LICENSE"):
                purpose = "licensing"
            elif name.endswith(".pdf"):
                purpose = "visual example"
            elif name == "requirements.txt":
                purpose = "dependency input"
            elif name == "laya-hooks.json":
                purpose = "executable hook registration"
            elif path.endswith(".json") and (path.startswith(("tests/behavioral/", "docs/migrations/"))
                                            or name == "behavioral-cases.json"):
                purpose = "structured scenario or migration evidence"
            else:
                continue
            writer.writerow([path, len(blob), sha(blob), purpose])


def export(source, output):
    if not __debug__:
        raise RuntimeError("Run with Python assertions enabled to verify the archived transcript checks")
    verified = {}
    isolation = {}
    score = scorecard(source, verified, exposure=isolation)
    if score != json.loads((source / "scorecard.json").read_text(encoding="utf-8")):
        raise ValueError("Scorecard differs from the complete set of registered scores")
    output.mkdir(exist_ok=True)
    supporting_files(output)
    exposure = {condition: {} for condition in "ABC"}
    assert score["winner"] in exposure
    runs = sorted(score["runs"], key=lambda row: (row["condition"], row["task"], row["replicate"]))
    packets = {}
    with (output / "tool-receipts.jsonl").open("w", encoding="utf-8") as tool_log:
        for row in runs:
            directory = source / row["id"]
            (opened, injected, total, first, calls), packet = verified[row["id"]]
            row.update({"input_tokens": total, "first_input_tokens": first, "tool_calls": calls,
                        "opened": sorted(opened), "injected": injected})
            per_condition = exposure[row["condition"]]
            for path in opened:
                per_condition[path] = per_condition.get(path, 0) + 1
            packets[row["id"]] = packet
            for receipt in read_jsonl(directory / "tool-receipts.jsonl"):
                tool_log.write(json.dumps({"id": row["id"], **receipt}, ensure_ascii=False) + "\n")
    with (output / "blind.jsonl").open("w", encoding="utf-8") as blind:
        for identifier, packet in sorted(packets.items()):
            blind.write(json.dumps({"id": identifier, **packet}, ensure_ascii=False) + "\n")
    score["median_input_tokens"] = {condition: statistics.median(row["input_tokens"]
        for row in runs if row["condition"] == condition) for condition in "ABC"}
    score["median_first_input_tokens"] = {condition: statistics.median(row["first_input_tokens"]
        for row in runs if row["condition"] == condition) for condition in "ABC"}
    score["isolation"] = {key: value for key, value in isolation.items() if key != "in_scope_files"}
    score["runs"] = runs
    dump(output / "scorecard.json", score)
    skills = set(runs[0]["injected"]["catalog_paths"])
    complete = isolation.get("visibility") == "overlay-v3"
    guidance = {c: set(isolation["in_scope_files"][c]) for c in "ABC"}
    paths = guidance["A"].union(*(exposure[c] for c in "ABC")) if complete else guidance["A"]
    with (output / "exposure.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        visibility_columns = [f"listable_{c}" for c in "ABC"] if complete else []
        writer.writerow(["path", "present_A", "present_B", "present_C", *visibility_columns, "runs_with_read_A",
                         "runs_with_read_B", "runs_with_read_C", "catalog_A", "catalog_B", "catalog_C", "root_injected"])
        for path in sorted(paths):
            listable = [int(path not in guidance["A"] or path in guidance[c]) for c in "ABC"]
            presence = [1, 1, 1] if complete else listable
            writer.writerow([path, *presence, *(listable if complete else []),
                             *(exposure[c].get(path, 0) for c in "ABC"), int(path in skills),
                             int(any(path in row["injected"]["catalog_paths"] for row in runs
                                     if row["condition"] == "B")), 0, int(path == "AGENTS.md")])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    export(args.source, args.output)
