"""Verify the archived evidence for a single historical solver and judge before awarding a score."""

from dataclasses import dataclass
import io
import json

from client import verify_startup
from run import SPEC, TOOLS, candidate_diff, git, root_guidance, sha, trial_assignment, trial_guidance, visible_paths


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def completed_thread(events, config):
    if not __debug__:
        raise ValueError("Transcript verification requires Python assertions")
    startup = next(event["result"] for event in events if event.get("id") == 2)
    assert startup["model"] == config["model"] and startup["instructionSources"] == []
    thread = startup["thread"]
    assert thread["ephemeral"] and thread["environments"] == []
    assert isinstance(thread["id"], str) and thread["id"].strip()
    assert any(event.get("method") == "thread/settings/updated"
               and event["params"]["threadSettings"]["effort"] == config["effort"] for event in events)
    assert [e["params"]["turn"]["status"] for e in events if e.get("method") == "turn/completed"] == ["completed"]
    return thread["id"]


def verify_solver(directory, row, version, source_tree, *, require_assignment=False, result=None):
    condition = row["condition"]
    assert git(directory / "repo", "rev-parse", "HEAD").decode().strip() == row["start_commit"]
    if source_tree is not None and git(directory / "repo", "rev-parse", "HEAD^{tree}").strip() != source_tree:
        raise ValueError("Trial tree differs from the registered source")
    available = set(git(directory / "repo", "ls-tree", "-rz", "--name-only", "HEAD").decode().split("\0")) - {""}
    if version in ("overlay-v2", "overlay-v3"):
        available = visible_paths(available, condition, structured=version == "overlay-v2")
    case = result if result is not None else json.loads((directory / "solver-result.json").read_bytes())
    if require_assignment or "assignment" in case:
        if json.dumps(case.get("assignment"), sort_keys=True) != json.dumps(trial_assignment(row), sort_keys=True):
            raise ValueError("Solver receipt has a different registered trial assignment")
    injected = json.loads((directory / "injection.json").read_text(encoding="utf-8"))
    events = read_jsonl(directory / "solver.jsonl")
    thread = completed_thread(events, SPEC["solver"])
    tools = [event["params"] for event in events if event.get("method") == "item/tool/call"]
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
    tokens = [e["params"]["tokenUsage"]["total"]["inputTokens"] for e in events
              if e.get("method") == "thread/tokenUsage/updated"]
    assert tokens and tokens[-1] == case["usage"]["total"]["inputTokens"]
    return thread, (opened, injected, tokens[-1], tokens[0], len(receipts))


@dataclass(frozen=True)
class JudgeTranscript:
    thread: str
    digest: str
    prompt: str
    verdict: dict

    def verify(self, verdict, packet):
        if (json.dumps(self.verdict, sort_keys=True) != json.dumps(verdict, sort_keys=True)
                or self.prompt != json.dumps(packet, ensure_ascii=False)):
            raise ValueError("Judge transcript differs from the verdict or anonymous packet")


def read_judge(directory, version, judge_instructions):
    raw = (directory / "judge.jsonl").read_bytes()
    with io.StringIO(raw.decode("utf-8"), newline=None) as stream:
        judge_events = [json.loads(line) for line in stream if line.strip()]
    thread = completed_thread(judge_events, SPEC["judge"])
    if version == "overlay-v3":
        verify_startup(judge_events, SPEC["judge"]["model"], judge_instructions, [])
    judged = [e["params"]["item"] for e in judge_events if e.get("method") == "item/completed"]
    message, = [i["content"] for i in judged if i["type"] == "userMessage"]
    content, = message
    prompt = content["text"]
    assert isinstance(prompt, str) and content == {"type": "text", "text": prompt, "text_elements": []}
    verdict = json.loads(next(i["text"] for i in reversed(judged) if i["type"] == "agentMessage"))
    assert not any(event.get("method") == "item/tool/call" for event in judge_events)
    assert all(i["type"] in {"userMessage", "agentMessage", "reasoning", "plan"} for i in judged)
    return JudgeTranscript(thread, sha(raw), prompt, verdict)


def verify_judge(directory, verdict, version, packet, judge_instructions):
    trace = read_judge(directory, version, judge_instructions)
    trace.verify(verdict, packet)
    return trace.thread
