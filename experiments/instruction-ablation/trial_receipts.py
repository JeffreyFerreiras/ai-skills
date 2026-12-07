"""Verify the archived evidence for a single historical solver and judge before awarding a score."""

import json

from client import verify_startup
from run import SPEC, TOOLS, candidate_diff, git, root_guidance, sha, trial_guidance, visible_paths


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def verify_run(directory, row, version, threads, packet, judge_instructions):
    if not __debug__:
        raise ValueError("Transcript verification requires Python assertions")
    condition = row["condition"]
    assert git(directory / "repo", "rev-parse", "HEAD").decode().strip() == row["start_commit"]
    available = set(git(directory / "repo", "ls-tree", "-rz", "--name-only", "HEAD").decode().split("\0")) - {""}
    if version in ("overlay-v2", "overlay-v3"):
        available = visible_paths(available, condition, structured=version == "overlay-v2")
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
    task = SPEC["tasks"][row["task"]]
    assert [item["content"] for item in completed if item["type"] == "userMessage"] == [
        [{"type": "text", "text": task["prompt"], "text_elements": []}]]
    opened = set()
    writes = {}
    root = git(directory / "repo", "show", "HEAD:AGENTS.md")
    if version in ("overlay-v2", "overlay-v3"):
        root = root_guidance(root, condition)
    for tool, receipt, reply in zip(tools, receipts, replies, strict=True):
        assert tool["tool"] == receipt["tool"] == reply["tool"]
        assert tool["tool"] in {"list_paths", "read_file", "write_file"}
        assert tool["arguments"] == reply["arguments"] and receipt["success"] == reply["success"]
        if reply["success"]:
            assert receipt["sha256"] == sha(reply["contentItems"][0]["text"].encode())
        assert receipt["selector"] == {key: value for key, value in tool["arguments"].items() if key != "text"}
        assert tool["arguments"].get("path") == receipt["path"]
        if receipt["tool"] == "write_file" and receipt["success"]:
            assert receipt["path"] in task["editable"]
            writes[receipt["path"]] = tool["arguments"]["text"].encode()
            assert receipt["sha256"] == sha(b"Written.")
        if receipt["tool"] == "list_paths" and receipt["success"]:
            prefix = tool["arguments"]["prefix"]
            listed = "\n".join(path for path in sorted(available) if path.startswith(prefix))
            assert receipt["sha256"] == sha(listed.encode())
        if receipt["tool"] == "read_file" and receipt["success"]:
            path = receipt["path"]
            assert path in available
            assert not path.startswith("tests/behavioral/") and not path.endswith("/expected-findings.json")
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
    if version == "overlay-v3":
        repo = directory / "repo"
        changed = set(git(repo, "diff", "HEAD", "--name-only", "-z").decode().split("\0")) - {""}
        assert changed <= writes.keys()
        assert all((repo / name).read_bytes() == content for name, content in writes.items())
        assert candidate_diff(repo, task["editable"]) == (directory / "candidate.diff").read_bytes()
        _, catalog, instructions = trial_guidance(directory / "repo", available, condition, SPEC["tasks"][row["task"]])
        catalog_bytes = "\n".join(catalog).encode()
        assert injected["catalog_sha256"] == sha(catalog_bytes) and injected["catalog_bytes"] == len(catalog_bytes)
        assert injected["catalog_paths"] == [entry.split(":", 1)[0] for entry in catalog]
        verify_startup(events, SPEC["solver"]["model"], instructions, TOOLS)
        verify_startup(judge_events, SPEC["judge"]["model"], judge_instructions, [])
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
    assert [i["content"] for i in judged if i["type"] == "userMessage"] == [
        [{"type": "text", "text": json.dumps(packet, ensure_ascii=False), "text_elements": []}]]
    assert json.loads(next(i["text"] for i in reversed(judged) if i["type"] == "agentMessage")) == row["judge"]
    assert not any(event.get("method") == "item/tool/call" for event in judge_events)
    assert all(i["type"] in {"userMessage", "agentMessage", "reasoning", "plan"} for i in judged)
    first = next(event["params"]["tokenUsage"]["total"]["inputTokens"]
                 for event in events if event.get("method") == "thread/tokenUsage/updated")
    return opened, injected, case["usage"]["total"]["inputTokens"], first, len(receipts)
