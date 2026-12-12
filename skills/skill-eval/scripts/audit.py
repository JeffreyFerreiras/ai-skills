"""Reconcile each app-server trace against the frozen prompt and a fresh fixture."""

import hashlib
import json
import subprocess

from transport import verify_startup


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def dispatch(trial, body, name, args):
    try:
        if name == "read_skill":
            require(not args and body is not None, "Skill unavailable")
            text = body
        else:
            text = trial.call(name, args)
        ok = True
    except subprocess.CalledProcessError as error:
        # Git stderr may contain local paths. Keep unsuccessful operations reproducible.
        text = f"Operation refused (exit {error.returncode}). Inspect current state."
        ok = False
    except ValueError as error:
        text = str(error)
        ok = False
    return {"success": ok, "contentItems": [{"type": "inputText", "text": text}]}


def audit(path, config, instructions, prompt, tools, callback=None):
    with path.open(encoding="utf-8") as stream:
        events = [json.loads(line) for line in stream]
    verify_startup(events, config["model"], instructions, tools)
    start, = [e["result"] for e in events if e.get("id") == 2 and "result" in e]
    thread = start["thread"]
    require(start["model"] == config["model"] and start["instructionSources"] == []
            and thread["ephemeral"] and thread["environments"] == [] and thread["id"], "Unexpected thread settings")

    def params(method):
        return [e["params"] for e in events if e.get("method") == method]

    require(any(p["threadSettings"]["effort"] == config["effort"] for p in params("thread/settings/updated")),
            "Wrong reasoning effort")
    require([p["turn"]["status"] for p in params("turn/completed")] == ["completed"], "Incomplete trial")
    items = [p["item"] for p in params("item/completed")]
    require(all(i["type"] in {"userMessage", "agentMessage", "plan", "reasoning", "dynamicToolCall"}
                for i in items), "Unexpected tool or input")
    messages = [i["content"] for i in items if i["type"] == "userMessage"]
    require(messages == [[{"type": "text", "text": prompt, "text_elements": []}]], "Mismatched input")
    calls = params("item/tool/call")
    results = [i for i in items if i["type"] == "dynamicToolCall"]
    allowed = {tool["name"] for tool in tools}
    for call, result in zip(calls, results, strict=True):
        name, args = call["tool"], call["arguments"]
        require(name in allowed and name == result["tool"] and args == result["arguments"], "Tool mismatch")
        replay = callback(name, args)
        require(all(result[k] == v for k, v in replay.items()), "Tool replay differs from recorded response")
    usage = [p["tokenUsage"]["total"] for p in params("thread/tokenUsage/updated")]
    answer = next(i["text"] for i in reversed(items) if i["type"] == "agentMessage")
    return answer, {
        "thread": thread["id"], "first_input_tokens": usage[0]["inputTokens"],
        "input_tokens": usage[-1]["inputTokens"], "output_tokens": usage[-1]["outputTokens"],
        "tool_calls": len(calls), "skill_opens": sum(i["tool"] == "read_skill" and i["success"] for i in results),
    }
