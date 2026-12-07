"""Verify transcript receipts and export the reproducible, anonymized evidence."""

import argparse
import csv
import json
from pathlib import Path
import statistics

from run import SPEC, dump, git, sha, source_files


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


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


def verify_run(directory, available):
    case = json.loads((directory / "solver-result.json").read_text(encoding="utf-8"))
    injected = json.loads((directory / "injection.json").read_text(encoding="utf-8"))
    events = read_jsonl(directory / "solver.jsonl")
    tools = [event["params"] for event in events if event.get("method") == "item/tool/call"]
    startup = next(event["result"] for event in events if event.get("id") == 2)
    assert startup["instructionSources"] == []
    assert startup["thread"]["ephemeral"] and startup["thread"]["environments"] == []
    assert startup["model"] == SPEC["solver"]["model"]
    assert any(event.get("method") == "thread/settings/updated"
               and event["params"]["threadSettings"]["effort"] == SPEC["solver"]["effort"] for event in events)
    assert all(event["params"]["item"]["type"] in {"agentMessage", "userMessage", "reasoning", "plan", "dynamicToolCall"}
               for event in events if event.get("method") == "item/completed")
    receipts = read_jsonl(directory / "tool-receipts.jsonl")
    opened = set()
    writes = {}
    for tool, receipt in zip(tools, receipts, strict=True):
        assert tool["tool"] == receipt["tool"]
        assert receipt["selector"] == {key: value for key, value in tool["arguments"].items() if key != "text"}
        assert tool["arguments"].get("path") == receipt["path"]
        if receipt["tool"] == "write_file" and receipt["success"]:
            writes[receipt["path"]] = tool["arguments"]["text"].encode()
            assert receipt["sha256"] == sha(b"Written.")
        if receipt["tool"] == "list_paths" and receipt["success"]:
            prefix = tool["arguments"]["prefix"]
            listed = "\n".join(path for path in sorted(available) if path.startswith(prefix))
            assert receipt["sha256"] == sha(listed.encode())
        if receipt["tool"] == "read_file" and receipt["success"]:
            path = receipt["path"]
            assert path in available
            start, end = (tool["arguments"].get(key, default) for key, default in
                          (("start", 1), ("end", None)))
            blob = writes.get(path)
            if blob is None:
                blob = git(directory / "repo", "show", f"HEAD:{path}")
            content = "".join(blob.decode().splitlines(keepends=True)[start - 1:end])
            assert receipt["sha256"] == sha(content.encode()), path
            opened.add(path)
    assert sorted(opened) == case["read_paths"]
    assert case["candidate_sha256"] == sha((directory / "candidate.diff").read_bytes())
    assert injected["root_sha256"] == sha(git(directory / "repo", "show", "HEAD:AGENTS.md"))
    judge_events = read_jsonl(directory / "judge.jsonl")
    judge_start = next(event["result"] for event in judge_events if event.get("id") == 2)
    assert judge_start["model"] == SPEC["judge"]["model"]
    assert not judge_start["instructionSources"]
    assert not any(event.get("method") == "item/tool/call" for event in judge_events)
    first = next(event["params"]["tokenUsage"]["total"]["inputTokens"]
                 for event in events if event.get("method") == "thread/tokenUsage/updated")
    return opened, injected, case["usage"]["total"]["inputTokens"], first, len(receipts)


def export(source, output):
    output.mkdir(exist_ok=True)
    supporting_files(output)
    score = json.loads((source / "scorecard.json").read_text(encoding="utf-8"))
    isolation = json.loads((source / "isolation.json").read_text(encoding="utf-8"))
    exposure = {condition: {} for condition in "ABC"}
    assert score["winner"] in exposure
    runs = sorted(score["runs"], key=lambda row: (row["condition"], row["task"], row["replicate"]))
    packets = {}
    with (output / "tool-receipts.jsonl").open("w", encoding="utf-8") as tool_log:
        for row in runs:
            directory = source / row["id"]
            available = {path for path in git(directory / "repo", "ls-tree", "-rz", "--name-only", "HEAD")
                         .decode().split("\0") if path}
            opened, injected, total, first, calls = verify_run(directory, available)
            row.update({"input_tokens": total, "first_input_tokens": first, "tool_calls": calls,
                        "opened": sorted(opened), "injected": injected})
            per_condition = exposure[row["condition"]]
            for path in opened:
                per_condition[path] = per_condition.get(path, 0) + 1
            blinded_path = source / "blind" / (row["id"] + ".json")
            assert sha(blinded_path.read_bytes()) == row["blind_sha256"]
            assert row["executed_diff_sha256"] == sha((directory / "candidate.diff").read_bytes())
            packets[row["id"]] = json.loads(blinded_path.read_text(encoding="utf-8"))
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
    with (output / "exposure.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["path", "present_A", "present_B", "present_C", "runs_with_read_A",
                         "runs_with_read_B", "runs_with_read_C", "catalog_A", "catalog_B", "catalog_C", "root_injected"])
        for path in isolation["in_scope_files"]["A"]:
            writer.writerow([path, *(int(path in isolation["in_scope_files"][c]) for c in "ABC"),
                             *(exposure[c].get(path, 0) for c in "ABC"), int(path in skills),
                             int(any(path in row["injected"]["catalog_paths"] for row in runs
                                     if row["condition"] == "B")), 0, int(path == "AGENTS.md")])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    export(args.source, args.output)
