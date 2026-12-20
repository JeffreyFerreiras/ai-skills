"""Reconcile each app-server trace against the frozen prompt and a fresh fixture."""

import hashlib
import json
import subprocess

from transport import empty_resource_lookup, turn_params, turn_receipt, verify_startup


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def dispatch(trial, body, name, args):
    try:
        if name == "read_guidance":
            require(not args and body is not None, "Guidance unavailable")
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


def matched_calls(events):
    """Pair parallel completions by ID, preserving the adapter's request order."""
    calls, results = {}, {}
    for event in events:
        if event.get("method") == "item/tool/call":
            call = event["params"]
            key = call.get("callId")
            require(isinstance(key, str) and key and key not in calls, "Missing or duplicate tool call ID")
            calls[key] = call
        elif event.get("method") == "item/completed":
            item = event["params"]["item"]
            if item["type"] == "dynamicToolCall":
                key = item.get("id")
                require(isinstance(key, str) and key in calls and key not in results,
                        "Unexpected or duplicate tool result ID")
                results[key] = item
    require(len(calls) == len(results), "Missing tool result")
    return [(call, results[key]) for key, call in calls.items()]


def audit(path, config, instructions, prompt, tools, callback=None, schema=None):
    with path.open(encoding="utf-8") as stream:
        events = [json.loads(line) for line in stream]
    verify_startup(events, config["model"], instructions, tools)
    start, = [e["result"] for e in events if e.get("id") == 2 and "result" in e]
    thread = start["thread"]
    require(start["model"] == config["model"] and start["instructionSources"] == []
            and thread["ephemeral"] and thread["environments"] == [] and thread["id"], "Unexpected thread settings")

    def params(method):
        return [e["params"] for e in events if e.get("method") == method]

    servers = [i for i, e in enumerate(events) if e.get("id") == 4 and "result" in e]
    require(len(servers) == 1 and events[servers[0]]["result"]["data"] == []
            and not events[servers[0]]["result"].get("nextCursor")
            and not params("mcpServer/startupStatus/updated"), "Unexpected or unverified MCP servers")
    settings = params("thread/settings/updated")
    require(settings and all(p["threadId"] == thread["id"] and
                             all(p["threadSettings"][key] == config[key] for key in ("model", "effort"))
                             for p in settings), "Wrong thread, model or reasoning effort")
    expected = turn_receipt(turn_params(thread["id"], config, prompt, schema))
    receipts = [i for i, event in enumerate(events) if "outbound_turn" in event]
    responses = [i for i, event in enumerate(events) if event.get("id") == 3 and "result" in event]
    require(len(receipts) == len(responses) == 1 and servers[0] < receipts[0] < responses[0]
            and events[receipts[0]]["outbound_turn"] == expected, "Missing or mismatched turn receipt")
    turn = events[responses[0]]["result"]["turn"]["id"]
    for method, status in (("turn/started", "inProgress"), ("turn/completed", "completed")):
        turns = params(method)
        require(turn and len(turns) == 1 and turns[0]["threadId"] == thread["id"]
                and turns[0]["turn"]["id"] == turn and turns[0]["turn"]["status"] == status,
                "Incomplete or mismatched turn")
    for method in ("item/completed", "item/tool/call", "thread/tokenUsage/updated"):
        require(all(p["threadId"] == thread["id"] and p["turnId"] == turn for p in params(method)),
                "Cross-thread or cross-turn evidence")
    items = [p["item"] for p in params("item/completed")]
    require(all(i["type"] in {"userMessage", "agentMessage", "plan", "reasoning", "dynamicToolCall"}
                or empty_resource_lookup(i) for i in items), "Unexpected tool or input")
    messages = [i["content"] for i in items if i["type"] == "userMessage"]
    require(messages == [[{"type": "text", "text": prompt, "text_elements": []}]], "Mismatched input")
    calls = matched_calls(events)
    results = [i for i in items if i["type"] == "dynamicToolCall"]
    allowed = {tool["name"] for tool in tools}
    for call, result in calls:
        name, args = call["tool"], call["arguments"]
        require(name in allowed and name == result["tool"] and args == result["arguments"], "Tool mismatch")
        replay = callback(name, args)
        require(all(result[k] == v for k, v in replay.items()), "Tool replay differs from recorded response")
    usage = [p["tokenUsage"]["total"] for p in params("thread/tokenUsage/updated")]
    answer = next(i["text"] for i in reversed(items) if i["type"] == "agentMessage")
    return answer, {
        "thread": thread["id"], "first_input_tokens": usage[0]["inputTokens"],
        "input_tokens": usage[-1]["inputTokens"], "output_tokens": usage[-1]["outputTokens"],
        "empty_resource_lookups": sum(empty_resource_lookup(i) for i in items),
        "tool_calls": len(calls), "guidance_opens": sum(i["tool"] == "read_guidance" and i["success"] for i in results),
    }
