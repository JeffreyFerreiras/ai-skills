import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from support import SCRIPTS
from queue_reply import read_reply


PEER = r"""
import json, sys
from pathlib import Path

case = json.loads(Path("case.json").read_text())
parent, worker, turn, reply, fault = [case[key] for key in ("parent", "worker", "turn", "reply", "fault")]
cwd = str(Path.cwd())

def send(**data):
    print(json.dumps(data), flush=True)

def append(name, kind, **payload):
    with (Path("sessions") / name).open("a") as output:
        print(json.dumps({"type": kind, "payload": payload}), file=output)
"""

SERVER = PEER + r"""
assert sys.argv[1:] == ["--stdio"]
for line in sys.stdin:
    request = json.loads(line)
    method, args = request["method"], request.get("params", {})
    with Path("commands").open("a") as log:
        print(method, file=log)
    if method == "initialized":
        continue
    seq = request["id"]
    if method == "initialize":
        send(id=seq, result={})
    elif method == "thread/read":
        thread = args["threadId"]
        target = "parent" if thread == parent else "worker"
        assert thread in [parent, worker] and args["includeTurns"] is False
        path = Path("brief.md") if fault == "home" else Path("sessions") / target
        send(id=seq, result={"thread": {"id": parent if fault == "identity" else thread, "cwd": cwd,
                                        "path": str(path.resolve()), "source": "remote" if fault == "source" else "vscode"}})
    elif method == "thread/resume":
        assert args["threadId"] == worker and args["sandbox"] == "workspace-write"
        assert args["runtimeWorkspaceRoots"] == [cwd] and args["config"]["model_reasoning_effort"] == "high"
        if fault == "owned":
            send(id=seq, error={"message": "already has an active writer"})
            continue
        sandbox = {"type": "workspaceWrite", "writableRoots": [], "networkAccess": False,
                   "excludeTmpdirEnvVar": False, "excludeSlashTmp": fault == "sandbox"}
        roots = {"extra-root": [cwd, str(Path.cwd().parent)], "changed-root": [str(Path.cwd().parent)],
                 "empty-roots": []}.get(fault, [cwd])
        runtime = {} if fault == "missing-roots" else {"runtimeWorkspaceRoots": roots}
        send(id=seq, result={"thread": {"id": worker}, "model": args["model"], "reasoningEffort": "high",
                             "approvalPolicy": args["approvalPolicy"], "approvalsReviewer": args["approvalsReviewer"],
                             "serviceTier": None if fault == "tier" else args["serviceTier"], "cwd": cwd,
                             "sandbox": sandbox, **runtime})
    elif method == "turn/start":
        assert args["threadId"] == worker and args["toolOutput"]["kind"] == "delegation"
        assert args["model"] == case["model"] and args["effort"] == "high" and args["serviceTier"] == "priority"
        assert args["approvalPolicy"] == "on-request" and args["approvalsReviewer"] == "auto_review"
        assert "private brief" in args["toolOutput"]["output"]
        send(id=seq, result={"turn": {"id": turn}})
        context = dict(case["context"], turn_id=turn)
        append("worker", "turn_context", **context)
        append("worker", "event_msg", type="task_complete", turn_id=turn)
        if fault == "drift":
            append("parent", "turn_context", **dict(context, turn_id=case["base"], approvals_reviewer="user"))
        if fault == "abort-before-queue":
            append("parent", "event_msg", type="turn_aborted", turn_id=case["base"])
        item = {"type": "agentMessage", "phase": "final_answer", "text": case["marker"] + "\nprivate result"}
        if fault != "missing":
            send(method="item/completed", params={"threadId": parent if fault == "thread" else worker,
                 "turnId": reply if fault == "turn" else turn, "item": item})
        send(method="turn/completed", params={"threadId": worker, "turn": {"id": turn,
                                             "status": "failed" if fault == "failure" else "completed"}})
"""

QUEUE = PEER + r"""
args = sys.argv[1:]
assert args[:3] == ["--thread", parent, "--message"] and args[4:] == (["--resume"] if case["resume"] else [])
notice = args[3]
with Path("calls").open("a") as log:
    print(notice, file=log)
if case["busy"]:
    append("parent", "event_msg", type="task_complete", turn_id=case["base"], last_agent_message="busy end")
item = {"type": "UserMessage", "content": [{"text": notice}]}
append("parent", "event_msg", type="item_completed", item=item, turn_id=reply)
receipt = notice.split("receipt=")[1]
append("parent", "event_msg", type="turn_aborted" if fault == "interrupt" else "task_complete",
       turn_id=reply, last_agent_message="ACK " + ("wrong" if fault == "ack" else receipt))
if case["resume"]:
    print("could not resume", file=sys.stderr)
"""


def identifier():
    return str(uuid.uuid4())


class ListenerAssignmentTests(unittest.TestCase):
    def prepare(self, *, fault="", marker="DONE", busy=False, resume=False):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name).resolve()
        (self.state / "sessions").mkdir()
        self.env = {key: os.environ[key] for key in ("SystemRoot", "USERPROFILE", "HOME") if key in os.environ}
        self.env["CODEX_HOME"] = str(self.state)
        self.job = uuid.uuid4().hex
        self.prefix = [sys.executable, "-B", str(SCRIPTS / "queue_listener.py"), "--state", str(self.state)]
        cli = Path(sys.executable).resolve()
        with cli.open("rb") as binary:
            digest = hashlib.file_digest(binary, "sha256").hexdigest()
        self.parent, self.worker, self.turn, self.reply = [identifier() for _ in range(4)]
        base, seed = identifier(), identifier()
        model = "gpt-6.3-astra"
        context = {"cwd": str(self.state), "approval_policy": "on-request", "approvals_reviewer": "auto_review",
                   "sandbox_policy": {"type": "workspace-write"}, "model": model, "effort": "high",
                   "permission_profile": {"rules": ["workspace"]}, "file_system_sandbox_policy": {"rules": []}}
        for name, thread, turn in (("parent", self.parent, base), ("worker", self.worker, seed)):
            settings = dict(context, turn_id=turn)
            if name == "worker" and fault == "profile":
                settings["permission_profile"] = None
            if name == "parent" and fault == "manual":
                settings["approvals_reviewer"] = "user"
            running = (name == "parent" and busy) or (name == "worker" and fault == "active")
            records = [
                {"type": "session_meta", "payload": {"id": thread, "source": "vscode"}},
                {"type": "turn_context", "payload": settings},
                {"type": "event_msg", "payload": {"type": "task_started" if running else "task_complete",
                                                  "turn_id": turn}},
            ]
            if name == "parent" and fault == "abort-before-dispatch":
                records.append({"type": "event_msg", "payload": {"type": "turn_aborted", "turn_id": turn}})
            (self.state / "sessions" / name).write_text("".join(json.dumps(row) + "\n" for row in records))
        case = dict(parent=self.parent, worker=self.worker, turn=self.turn, reply=self.reply, fault=fault,
                    model=model, context=context, base=base, marker=marker, resume=resume, busy=busy)
        (self.state / "case.json").write_text(json.dumps(case))
        (self.state / "app-server").write_text(SERVER)
        (self.state / "queue").write_text(QUEUE)
        brief = self.state / "brief.md"
        brief.write_text("private brief")
        self.args = ["run", self.job, "--codex", str(cli), "--sha256", digest, "--brief", str(brief),
                     "--parent", self.parent, "--parent-turn", identifier() if fault == "stale" else base,
                     "--worker", self.worker, "--worker-turn", seed, "--model", model, "--effort", "high",
                     "--authorized", "--verified-auto-match", "--speed", "fast", "--ack-timeout", "3"]
        if resume:
            self.args.append("--resume")

    def invoke(self, *args):
        return subprocess.run([*self.prefix, *args], env=self.env, capture_output=True, text=True, timeout=15)

    def test_busy_and_idle_completion_and_blocker(self):
        for busy in (True, False):
            for marker, event in (("DONE", "completed"), ("NEEDS_INPUT", "blocked")):
                with self.subTest(busy=busy, marker=marker):
                    self.prepare(marker=marker, busy=busy, resume=not busy)
                    result = self.invoke(*self.args)
                    self.assertEqual(0, result.returncode, result.stderr)
                    row = json.loads(result.stdout)
                    self.assertEqual((self.turn, event, self.reply, 1, 1),
                                     (row["turn"], row["event"], row["reply_turn"], row["acknowledged"], row["closed"]))
                    self.assertEqual("accepted" if busy else "warning", row["delivery"])
                    self.assertLessEqual(row["queued_at"], row["queue_returned_at"])
                    notice = (self.state / "calls").read_text()
                    self.assertNotIn("private", notice + result.stdout)
                    self.assertIn(f"job={self.job} worker={self.worker} turn={self.turn} event={event}", notice)
                    self.assertEqual(marker + "\nprivate result\n", (self.state / f"{self.job}.report.md").read_text())

    def test_no_dispatch_when_unverified_or_occupied(self):
        for fault in ("manual", "profile", "stale", "active", "owned", "identity", "tier", "sandbox", "home", "source"):
            with self.subTest(fault=fault):
                self.prepare(fault=fault)
                self.assertEqual(1, self.invoke(*self.args).returncode)
                self.assertNotIn("turn/start", (self.state / "commands").read_text())
                self.assertFalse((self.state / "calls").exists())

    def test_interrupted_parent_prevents_dispatch_or_notification(self):
        for fault in ("abort-before-dispatch", "abort-before-queue"):
            with self.subTest(fault=fault):
                self.prepare(fault=fault, busy=True)
                result = self.invoke(*self.args)
                self.assertEqual(1, result.returncode)
                self.assertIn("Interrupted CLI turn", result.stderr)
                commands = (self.state / "commands").read_text()
                self.assertEqual(fault == "abort-before-queue", "thread/resume" in commands)
                self.assertEqual(fault == "abort-before-queue", "turn/start" in commands)
                self.assertFalse((self.state / "calls").exists())

    def test_exact_runtime_workspace_roots_required_before_start(self):
        for fault in ("missing-roots", "empty-roots", "extra-root", "changed-root"):
            with self.subTest(fault=fault):
                self.prepare(fault=fault)
                result = self.invoke(*self.args)
                self.assertEqual(1, result.returncode)
                self.assertIn("runtime workspace roots", result.stderr)
                commands = (self.state / "commands").read_text()
                self.assertIn("thread/resume", commands)
                self.assertNotIn("turn/start", commands)
                self.assertFalse((self.state / "calls").exists())

    def test_ineligible_host_and_missing_opt_in(self):
        self.prepare()
        for key in ("HERDR_ENV", "HC_TERMINAL_ID", "SSH_CONNECTION"):
            self.env[key] = "1"
            self.assertEqual(1, self.invoke(*self.args).returncode)
            del self.env[key]
        for option in ("--authorized", "--verified-auto-match"):
            self.assertEqual(2, self.invoke(*(arg for arg in self.args if arg != option)).returncode)
        self.assertFalse((self.state / "commands").exists())

    def test_overlapping_assignments_share_one_parent_reservation(self):
        self.prepare(fault="ack")
        other = self.args.copy()
        other[1] = uuid.uuid4().hex
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.invoke, *self.args)
            second = pool.submit(self.invoke, *other)
            errors = [first.result().stderr, second.result().stderr]
        self.assertEqual(1, sum("outstanding listener" in error for error in errors))
        self.assertEqual(1, (self.state / "commands").read_text().count("thread/resume"))

    def test_missing_or_wrong_worker_evidence_and_parent_drift(self):
        for fault in ("missing", "thread", "turn", "failure", "drift"):
            with self.subTest(fault=fault):
                self.prepare(fault=fault)
                self.assertEqual(1, self.invoke(*self.args).returncode)
                self.assertIn("turn/start", (self.state / "commands").read_text())
                self.assertFalse((self.state / "calls").exists())

    def test_no_duplicate_dispatch_or_queue_after_lost_ack(self):
        for fault in ("interrupt", "ack"):
            self.prepare(fault=fault, marker="BLOCKED")
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _: self.invoke(*self.args), range(2)))
            self.assertEqual([1, 1], [result.returncode for result in results])
            row = json.loads(self.invoke("status", self.job).stdout)
            self.assertEqual(("accepted", "blocked", 0, 0),
                             (row["delivery"], row["event"], row["acknowledged"], row["closed"]))
            self.assertEqual(0, self.invoke("close", self.job, "--reconciled").returncode)
            self.assertEqual(1, self.invoke(*self.args).returncode)
            self.assertEqual(1, (self.state / "commands").read_text().count("turn/start"))
            self.assertEqual(1, len((self.state / "calls").read_text().splitlines()))

    def test_receipt_on_another_turn_is_not_an_ack(self):
        item = {"type": "UserMessage", "content": [{"text": "notice"}]}
        events = [{"type": "item_completed", "item": item, "turn_id": identifier()},
                  {"type": "task_complete", "turn_id": identifier(), "last_agent_message": "ACK token"}]
        stream = io.BytesIO(b"".join(json.dumps({"type": "event_msg", "payload": event}).encode() + b"\n"
                                     for event in events))
        with self.assertRaises(TimeoutError):
            read_reply(stream, lambda _: False, identifier(), "notice", "token", 1)
