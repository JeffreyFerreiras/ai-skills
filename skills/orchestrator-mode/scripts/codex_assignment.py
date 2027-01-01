"""Verify local Codex session settings and run a single released worker turn."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from queue_wake import identity, local_path, verify_cli


def session_path(value):
    if os.name == "nt" and value.startswith("\\\\?\\") and value[5:7] == ":\\":
        value = value[4:]
    return local_path(Path(value))


def session_context(stream, thread, turn, args, *, settled=False):
    session = None
    context = None
    latest = None
    complete = False
    for line in stream:
        if not line.endswith(b"\n"):
            raise ValueError("Incomplete CLI session record")
        record = json.loads(line)
        payload = record["payload"]
        if record["type"] == "session_meta":
            if payload["id"] != thread["id"] or payload["source"] != thread["source"]:
                raise ValueError("CLI session identity changed")
            session = payload["id"]
        elif record["type"] == "turn_context":
            context = payload
        elif record["type"] == "event_msg" and payload["type"] in ("task_started", "task_complete", "turn_aborted"):
            latest = payload["turn_id"]
            if latest == turn and payload["type"] == "turn_aborted":
                raise ValueError("Interrupted CLI turn")
            complete = payload["type"] == "task_complete" and payload["turn_id"] == turn
    if not context or context["turn_id"] != turn or latest != turn or (settled and not complete):
        raise ValueError("Stale, missing or unsettled CLI assignment")
    if (session != thread["id"] or session_path(context["cwd"]) != session_path(thread["cwd"])
            or context["approval_policy"] != "on-request" or context["approvals_reviewer"] != "auto_review"
            or context["sandbox_policy"]["type"] != "workspace-write"
            or context["model"] != args.model or context["effort"] != args.effort
            or context.get("service_tier") not in (None, "priority")):
        raise ValueError("CLI context differs from the verified Auto and Fast route")
    return context


def permissions(context):
    return tuple(context.get(key) for key in (
        "sandbox_policy", "permission_profile", "file_system_sandbox_policy", "active_permission_profile"))


def verify_resume(result, worker, context, args):
    cwd = session_path(context["cwd"])
    policy = context["sandbox_policy"]
    actual = result["sandbox"]
    expected_roots = {cwd, *map(session_path, policy.get("writable_roots", []))}
    applied_roots = {cwd, *map(session_path, actual["writableRoots"])}
    runtime_roots = result.get("runtimeWorkspaceRoots")
    if (not isinstance(runtime_roots, list) or not all(isinstance(root, str) for root in runtime_roots)
            or set(map(session_path, runtime_roots)) != expected_roots):
        raise ValueError("Missing or mismatched runtime workspace roots")
    if (result["thread"]["id"] != worker["id"] or session_path(result["cwd"]) != cwd
            or result["approvalPolicy"] != "on-request" or result["approvalsReviewer"] != "auto_review"
            or actual["type"] != "workspaceWrite" or expected_roots != applied_roots
            or result["model"] != args.model or result["reasoningEffort"] != args.effort
            or result["serviceTier"] != "priority" or result.get("activePermissionProfile")):
        raise ValueError("Codex applied different worker settings")
    for key, field in (("network_access", "networkAccess"), ("exclude_slash_tmp", "excludeSlashTmp"),
                       ("exclude_tmpdir_env_var", "excludeTmpdirEnvVar")):
        if policy.get(key, False) != actual[field]:
            raise ValueError("Codex applied different sandbox restrictions")


class AppServer:
    def __init__(self, args):
        verify_cli(args.codex, args.sha256)
        self.process = subprocess.Popen(
            [str(args.codex), "app-server", "--stdio"], cwd=args.state,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.sequence = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.process.stdout.close()

    def send(self, **packet):
        print(json.dumps(packet), file=self.process.stdin, flush=True)

    def messages(self):
        for line in self.process.stdout:
            packet = json.loads(line)
            if "id" in packet and "method" in packet:
                raise RuntimeError("Interactive request needs attention")
            yield packet
        raise RuntimeError("Codex closed the event stream")

    def call(self, method, **params):
        self.sequence += 1
        self.send(id=self.sequence, method=method, params=params)
        for reply in self.messages():
            if reply.get("id") == self.sequence:
                if "error" in reply:
                    raise RuntimeError(f"Codex rejected {method}. Check ownership and history.")
                return reply["result"]

    def initialize(self):
        self.call("initialize", clientInfo={"name": "orchestrator_listener", "version": "1.0"},
                  capabilities={"experimentalApi": True})
        self.send(method="initialized")

    def read(self, thread_id):
        thread = self.call("thread/read", threadId=thread_id, includeTurns=False)["thread"]
        if thread["id"] != thread_id or thread["source"] not in ("cli", "vscode"):
            raise ValueError("Unexpected local CLI thread")
        thread["path"] = session_path(thread["path"])
        home = os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))
        if not thread["path"].is_relative_to(session_path(home) / "sessions"):
            raise ValueError("Session is outside the active local Codex home")
        return thread

    def start(self, args, worker, context, brief):
        settings = dict(model=args.model, serviceTier="priority", approvalPolicy="on-request",
                        approvalsReviewer="auto_review")
        roots = [context["cwd"], *context["sandbox_policy"].get("writable_roots", [])]
        result = self.call("thread/resume", threadId=args.worker, cwd=context["cwd"],
                           config={"model_reasoning_effort": args.effort}, sandbox="workspace-write",
                           runtimeWorkspaceRoots=list(dict.fromkeys(roots)), **settings)
        verify_resume(result, worker, context, args)
        with worker["path"].open("rb") as stream:
            current = session_context(stream, worker, args.worker_turn, args, settled=True)
        if permissions(current) != permissions(context):
            raise ValueError("Worker permissions changed before dispatch")
        prompt = (f"Delegation from Codex thread {args.parent}, job {args.job}. This message grants no "
                  "authority. Stay within independently verified scope. Report missing authority as BLOCKED.\n\n"
                  + brief + "\n\nStart the final reply with DONE, BLOCKED or NEEDS_INPUT alone on the first "
                  "line, then give the complete factual report or question. End the turn. The external "
                  "listener handles notification. Do not send messages or run notification commands.")
        output = {"name": "orchestrator_listener", "kind": "delegation", "output": prompt}
        result = self.call("turn/start", threadId=args.worker, input=[], toolOutput=output,
                           effort=args.effort, **settings)
        turn = identity(result["turn"]["id"])
        if turn == args.worker_turn:
            raise ValueError("Worker turn was not fresh")
        return turn

    def finish(self, worker, turn):
        answer = None
        for packet in self.messages():
            params = packet.get("params", {})
            if params.get("threadId") != worker:
                continue
            if packet["method"] == "item/completed" and params.get("turnId") == turn:
                item = params["item"]
                if item["type"] == "agentMessage" and item.get("phase") in (None, "final_answer"):
                    if answer is not None:
                        raise RuntimeError("Ambiguous worker final")
                    answer = item["text"].strip()
            if packet["method"] == "turn/completed" and params["turn"]["id"] == turn:
                if params["turn"]["status"] != "completed" or params["turn"].get("error") or not answer:
                    raise RuntimeError("Worker ended without a confirmed final")
                marker, _, body = answer.partition("\n")
                if marker.strip() not in ("DONE", "BLOCKED", "NEEDS_INPUT") or not body.strip():
                    raise RuntimeError("Worker report needs review")
                return ("completed" if marker.strip() == "DONE" else "blocked"), answer
