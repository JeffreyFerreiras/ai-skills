"""Minimal stdio client for the Codex app-server evaluation transport."""

import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import threading
from tempfile import TemporaryDirectory


OPTIONS = [
    "--disable", "apps", "--disable", "mcp_connection_sharing", "-c", "mcp_servers={}",
    "--disable", "shell_tool", "--disable", "plugins", "--disable", "hooks",
    "--disable", "js_repl", "--disable", "multi_agent", "--disable", "multi_agent_v2",
    "--enable", "skip_host_skill_discovery", "--enable", "omit_skill_descriptions",
    "-c", "project_doc_max_bytes=0", "-c", 'web_search="disabled"',
]

BASE_INSTRUCTIONS = ("You are solving the assigned task. Use only the supplied task interface. "
                     "There are no external resources. Do not use shell or MCP lookups.")


def empty_resource_lookup(item):
    # Codex may probe its own empty registry even with all servers disabled.
    empty = {"list_mcp_resources": '{"resources":[]}', "list_mcp_resource_templates": '{"resourceTemplates":[]}'}
    tool = item.get("tool")
    return (item.get("type") == "mcpToolCall" and item.get("server") == "codex" and tool in empty
            and item.get("arguments") == {} and item.get("status") == "completed" and item.get("error") is None
            and item.get("result") == {"content": [{"type": "text", "text": empty[tool]}],
                                       "structuredContent": None, "_meta": None})


def startup_digest(model, base, instructions, tools):
    encoded = json.dumps([model, base, instructions, tools], ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(encoded.encode()).hexdigest()


def verify_startup(events, model, instructions, tools):
    receipts = [(i, e["outbound_start"]) for i, e in enumerate(events) if "outbound_start" in e]
    responses = [i for i, e in enumerate(events) if e.get("id") == 2 and "result" in e]
    expected = {"request_id": 2, "guidance_and_tools_sha256": startup_digest(model, BASE_INSTRUCTIONS, instructions, tools)}
    if len(receipts) != 1 or receipts[0][1] != expected or len(responses) != 1 or receipts[0][0] >= responses[0]:
        raise ValueError("Missing or mismatched outbound thread/start receipt")
    return True


def turn_params(thread_id, config, prompt, schema):
    params = {"threadId": thread_id, "model": config["model"], "effort": config["effort"],
              "environments": [], "input": [{"type": "text", "text": prompt, "text_elements": []}]}
    if schema is not None:
        params["outputSchema"] = schema
    return params


def turn_receipt(params):
    encoded = json.dumps(params, sort_keys=True, separators=(",", ":")).encode()
    return {"request_id": 3, "params_sha256": hashlib.sha256(encoded).hexdigest()}


def auth_file():
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "auth.json"


def model_environment(profile):
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("CODEX_", "MCP_", "OPENAI_"))}
    if not os.environ.get("AI_SKILLS_EVAL_WSL_CODEX"):
        shutil.copyfile(auth_file(), profile / "auth.json")
        env["CODEX_HOME"] = str(profile)
    return env


def executable():
    return os.environ.get("CODEX_APP_RUNTIME_CLI_PATH") or shutil.which("codex")


def launch(cwd):
    binary = os.environ.get("AI_SKILLS_EVAL_WSL_CODEX")
    if not binary:
        return [executable(), "app-server", *OPTIONS], str(cwd)

    def wsl_path(path):
        return subprocess.check_output(["wsl", "-d", "Ubuntu", "--exec", "wslpath", "-a", str(path)],
                                       text=True, encoding="utf-8").strip()

    wrapper = Path(__file__).resolve().with_name("isolated-codex.sh")
    argv = ["wsl", "-d", "Ubuntu", "-u", "root", "--cd", "/tmp", "--exec",
            "unshare", "--mount", "--propagation", "private", "/bin/sh", "-c",
            wrapper.read_text(encoding="utf-8"), "isolated-codex",
            wsl_path(binary), wsl_path(auth_file().resolve()), "app-server", *OPTIONS]
    return argv, "/root/adapter"


def listed_models(request):
    options = {}
    cursor = None
    seen = set()
    while True:
        page = request(2 + len(seen), "model/list", {"includeHidden": False, "cursor": cursor})
        for row in page["data"]:
            if not row.get("hidden"):
                options[row["model"]] = tuple(item["reasoningEffort"] for item in row["supportedReasoningEfforts"])
        cursor = page.get("nextCursor")
        if not cursor:
            return options
        if cursor in seen:
            raise RuntimeError("Repeated model catalog cursor")
        seen.add(cursor)


def executor_catalog():
    """Use the isolated executor's listing without starting a thread or model turn."""
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        return _app_server(root, root / "catalog.jsonl")


def run_model(cwd, config, instructions, prompt, trace, tools=(), call=None, schema=None):
    """Start a new process and ephemeral thread. Never pass a prior transcript."""
    return _app_server(cwd, trace, config, instructions, prompt, tools, call, schema)


def _app_server(cwd, trace, config=None, instructions=None, prompt=None, tools=(), call=None, schema=None):
    command, model_cwd = launch(cwd)
    with (TemporaryDirectory() as profile, trace.open("x", encoding="utf-8") as log,
          trace.with_suffix(".stderr").open("xb") as err):
        env = model_environment(Path(profile))
        with subprocess.Popen(
            command, cwd=Path(__file__).parent if command[0] == 'wsl' else cwd, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err,
            text=True, encoding="utf-8",
        ) as proc:
            events = queue.Queue()

            def receive():
                try:
                    for line in proc.stdout:
                        events.put(json.loads(line))
                finally:
                    events.put(None)

            threading.Thread(target=receive, daemon=True).start()

            def send(message):
                wire = json.dumps(message, ensure_ascii=True)
                proc.stdin.write(wire + "\n")
                proc.stdin.flush()
                if message.get("method") == "thread/start":
                    sent = json.loads(wire)
                    params = sent["params"]
                    receipt = startup_digest(params["model"], params["baseInstructions"],
                                             params["developerInstructions"], params["dynamicTools"])
                    log.write(json.dumps({"outbound_start": {"request_id": sent["id"],
                                         "guidance_and_tools_sha256": receipt}}) + "\n")

                if message.get("method") == "turn/start":
                    log.write(json.dumps({"outbound_turn": turn_receipt(json.loads(wire)["params"])}) + "\n")

            def next_event():
                event = events.get(timeout=105)
                if event is None:
                    raise RuntimeError(f"App server closed; see {trace.with_suffix('.stderr')}")
                log.write(json.dumps(event, ensure_ascii=False) + "\n")
                if event.get("method") == "mcpServer/startupStatus/updated":
                    raise RuntimeError("Unexpected MCP server in isolated evaluation")
                if event.get("error"):
                    raise RuntimeError(str(event["error"]))
                return event

            def request(number, method, params):
                send({"id": number, "method": method, "params": params})
                while (event := next_event()).get("id") != number:
                    if "id" in event and "method" in event:
                        raise RuntimeError(f"Unexpected server request: {event['method']}")
                return event["result"]

            try:
                request(1, "initialize", {
                    "clientInfo": {"name": "instruction-eval", "version": "1.0.0"},
                    "capabilities": {"experimentalApi": True},
                })
                send({"method": "initialized"})
                if config is None:
                    return listed_models(request)
                thread = request(2, "thread/start", {
                    "cwd": model_cwd, "model": config["model"],
                    "allowProviderModelFallback": False, "approvalPolicy": "never",
                    "sandbox": "read-only", "ephemeral": True, "environments": [],
                    "baseInstructions": BASE_INSTRUCTIONS,
                    "developerInstructions": instructions, "dynamicTools": tools,
                })
                if thread["model"] != config["model"]:
                    raise RuntimeError(f"Unexpected model: {thread['model']}")
                if thread["instructionSources"]:
                    raise RuntimeError("Global or ambient instructions loaded")
                servers = request(4, "mcpServerStatus/list", {})
                if servers["data"] or servers.get("nextCursor"):
                    raise RuntimeError("Unexpected configured MCP servers")
                params = turn_params(thread["thread"]["id"], config, prompt, schema)
                request(3, "turn/start", params)
                notes = []
                usage = {}
                while True:
                    event = next_event()
                    method = event.get("method")
                    params = event.get("params", {})
                    if "id" in event and method:
                        if method != "item/tool/call" or call is None:
                            raise RuntimeError(f"Unaccounted tool: {method}")
                        result = call(params["tool"], params["arguments"])
                        send({"id": event["id"], "result": result})
                    elif method == "item/completed":
                        item = params["item"]
                        if item["type"] == "agentMessage":
                            notes.append(item["text"])
                        elif (item["type"] not in {"userMessage", "reasoning", "plan", "dynamicToolCall"}
                              and not empty_resource_lookup(item)):
                            raise RuntimeError(f"Unaccounted item: {item['type']}")
                    elif method == "thread/tokenUsage/updated":
                        usage = params["tokenUsage"]
                    elif method == "turn/completed":
                        if params["turn"]["status"] != "completed":
                            raise RuntimeError(str(params["turn"]))
                        return notes[-1] if notes else "", usage
            finally:
                proc.stdin.close()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
