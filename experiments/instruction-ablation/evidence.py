"""Verify transcript receipts and export the reproducible, anonymized evidence."""

import argparse
import csv
import json
from pathlib import Path
import statistics

from grade import scorecard
from run import SPEC, dump, git, root_guidance, sha, source_files, visible_paths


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


def verify_run(directory, available, row, overlay, threads, packet):
    condition = row["condition"]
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
    completed = [e["params"]["item"] for e in events if e.get("method") == "item/completed"]
    replies = [item for item in completed if item["type"] == "dynamicToolCall"]
    assert [item["content"][0]["text"] for item in completed if item["type"] == "userMessage"] == [SPEC["tasks"][row["task"]]["prompt"]]
    opened = set()
    writes = {}
    root = git(directory / "repo", "show", "HEAD:AGENTS.md")
    if overlay:
        root = root_guidance(root, condition)
    for tool, receipt, reply in zip(tools, receipts, replies, strict=True):
        assert tool["tool"] == receipt["tool"] == reply["tool"]
        assert tool["arguments"] == reply["arguments"] and receipt["success"] == reply["success"]
        if reply["success"]:
            assert receipt["sha256"] == sha(reply["contentItems"][0]["text"].encode())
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
                blob = root if path == "AGENTS.md" else git(directory / "repo", "show", f"HEAD:{path}")
            content = "".join(blob.decode().splitlines(keepends=True)[start - 1:end])
            assert receipt["sha256"] == sha(content.encode()), path
            opened.add(path)
    assert sorted(opened) == case["read_paths"]
    assert case["candidate_sha256"] == sha((directory / "candidate.diff").read_bytes())
    assert injected["root_sha256"] == sha(root)
    judge_events = read_jsonl(directory / "judge.jsonl")
    for trace in (events, judge_events):
        assert [e["params"]["turn"]["status"] for e in trace if e.get("method") == "turn/completed"] == ["completed"]
    judge_start = next(event["result"] for event in judge_events if event.get("id") == 2)
    assert judge_start["model"] == SPEC["judge"]["model"]
    assert not judge_start["instructionSources"]
    assert judge_start["thread"]["ephemeral"] and judge_start["thread"]["environments"] == []
    assert any(e.get("method") == "thread/settings/updated" and e["params"]["threadSettings"]["effort"] == SPEC["judge"]["effort"] for e in judge_events)
    for details in (startup, judge_start):
        thread = details["thread"]["id"]
        assert thread not in threads
        threads.add(thread)
    judged = [e["params"]["item"] for e in judge_events if e.get("method") == "item/completed"]
    assert [json.loads(i["content"][0]["text"]) for i in judged if i["type"] == "userMessage"] == [packet]
    assert json.loads(next(i["text"] for i in reversed(judged) if i["type"] == "agentMessage")) == row["judge"]
    assert not any(event.get("method") == "item/tool/call" for event in judge_events)
    first = next(event["params"]["tokenUsage"]["total"]["inputTokens"]
                 for event in events if event.get("method") == "thread/tokenUsage/updated")
    return opened, injected, case["usage"]["total"]["inputTokens"], first, len(receipts)


def export(source, output):
    if not __debug__:
        raise RuntimeError("Run with Python assertions enabled to verify the archived transcript checks")
    score = scorecard(source)
    if score != json.loads((source / "scorecard.json").read_text(encoding="utf-8")):
        raise ValueError("Scorecard differs from the complete set of registered scores")
    output.mkdir(exist_ok=True)
    supporting_files(output)
    isolation = json.loads((source / "isolation.json").read_text(encoding="utf-8"))
    overlay = isolation.get("visibility") == "overlay-v2"
    exposure = {condition: {} for condition in "ABC"}
    assert score["winner"] in exposure
    runs = sorted(score["runs"], key=lambda row: (row["condition"], row["task"], row["replicate"]))
    packets = {}
    threads = set()
    with (output / "tool-receipts.jsonl").open("w", encoding="utf-8") as tool_log:
        for row in runs:
            directory = source / row["id"]
            available = {path for path in git(directory / "repo", "ls-tree", "-rz", "--name-only", "HEAD")
                         .decode().split("\0") if path}
            if overlay:
                available = visible_paths(available, row["condition"])
            blinded_path = source / "blind" / (row["id"] + ".json")
            packet = json.loads(blinded_path.read_text(encoding="utf-8"))
            opened, injected, total, first, calls = verify_run(directory, available, row, overlay, threads, packet)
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
