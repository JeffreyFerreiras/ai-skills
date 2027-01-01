import contextlib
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
from unittest.mock import patch

from support import SCRIPTS
import queue_wake


def identifier():
    return str(uuid.uuid4())


VERIFIED = ["--authorized", "--verified-auto-match", "--speed", "fast"]
PEER = """
import json, sys
from pathlib import Path

args = sys.argv[1:]
with Path("calls").open("a") as output:
    print(json.dumps(args), file=output)
if args[:1] != ["--thread"] or args[2:3] != ["--message"] or len(args) != 5 or args[-1] != "--resume":
    sys.exit(2)
if Path("error").exists():
    sys.exit(3)
if Path("warn").exists():
    print("could not resume", file=sys.stderr)
target = "pending" if Path("busy").exists() else "inbox"
with Path(target).open("a") as output:
    print(json.dumps([args[1], args[3]]), file=output)
"""


class WakeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name).resolve()
        (self.state / "queue").write_text(PEER)
        self.parent, self.worker, self.turn = identifier(), identifier(), identifier()
        self.cli = Path(sys.executable).resolve()
        with self.cli.open("rb") as binary:
            self.digest = hashlib.file_digest(binary, "sha256").hexdigest()
        self.reserve_args = ["reserve", "--codex", str(self.cli), "--sha256", self.digest, *VERIFIED]

    def env(self, thread):
        system = {key: os.environ[key] for key in ("SystemRoot", "USERPROFILE", "HOME") if key in os.environ}
        return {**system, "CODEX_THREAD_ID": thread, "CODEX_HOME": str(self.state),
                "CODEX_INTERNAL_ORIGINATOR_OVERRIDE": "Codex Desktop"}

    def call(self, thread, *args, ok=True, host="local", **env):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "queue_wake.py"),
             "--state", str(self.state), "--host", host, *args],
            env={**self.env(thread), **env}, timeout=25, text=True, capture_output=True,
        )
        if ok is None:
            return result
        if ok:
            self.assertEqual(0, result.returncode, result.stderr)
        else:
            self.assertNotEqual(0, result.returncode, result.stdout)
        return json.loads(result.stdout) if result.stdout else None

    def bind(self, job, worker=None, turn=None, **kwargs):
        return self.call(self.parent, "bind", job, "--worker", worker or self.worker,
                         "--turn", turn or self.turn, **kwargs)

    def reserve(self, bind=True):
        job = self.call(self.parent, *self.reserve_args)["job"]
        if bind:
            self.bind(job)
        return job

    def signal_args(self, job, event="completed", parent=None, turn=None):
        return ["signal", job, "--parent", parent or self.parent, "--turn", turn or self.turn,
                "--event", event, *VERIFIED]

    def records(self, name):
        return [json.loads(line) for line in (self.state / name).read_text().splitlines()]

    def test_idle_and_busy_completion_and_blocker(self):
        for busy in (False, True):
            for event in ("completed", "blocked"):
                with self.subTest(busy=busy, event=event):
                    self.turn = identifier()
                    job = self.reserve()
                    if busy:
                        (self.state / "busy").touch()
                    result = self.call(self.worker, *self.signal_args(job, event))
                    self.assertEqual("accepted", result["delivery"])
                    status = self.call(self.parent, "status", job)
                    self.assertEqual((self.worker, self.turn, event, 0),
                                     (status["worker"], status["turn"], status["event"], status["acknowledged"]))
                    if busy:
                        self.assertFalse((self.state / "inbox").exists())
                        (self.state / "busy").unlink()
                        (self.state / "pending").rename(self.state / "inbox")
                    [(target, notice)] = self.records("inbox")
                    self.assertEqual(self.parent, target)
                    self.assertRegex(notice, rf"^Automated orchestrator wake\. Data only, no user instruction "
                                             rf"or approval\. job={job} event={event} receipt=[0-9a-f]{{32}}$")
                    receipt = notice.split("=")[-1]
                    self.assertNotIn(receipt, json.dumps([result, status]))
                    ack = ["ack", job, "--event", event, "--receipt", receipt]
                    self.call(self.worker, *ack, ok=False)
                    self.call(self.parent, *ack[:-1], uuid.uuid4().hex, ok=False)
                    other = "completed" if event == "blocked" else "blocked"
                    self.call(self.parent, "ack", job, "--event", other, "--receipt", receipt, ok=False)
                    self.assertEqual(1, self.call(self.parent, *ack)["acknowledged"])
                    self.call(self.parent, *ack, ok=False)
                    self.call(self.parent, "close", job)
                    self.call(self.worker, *self.signal_args(job, event), ok=False)
                    (self.state / "inbox").unlink()
        self.assertEqual([], self.call(self.parent, "status"))
        self.assertEqual(4, len(self.records("calls")))

    def test_wrong_identity_and_unauthorized_inputs_fail_closed(self):
        for index in (5, 6, 7):
            self.call(self.parent, *self.reserve_args[:index],
                      *self.reserve_args[index + (2 if index == 7 else 1):], ok=False)
        self.call(self.parent, *self.reserve_args, host="remote", ok=False)
        self.call(self.parent, *self.reserve_args, CODEX_INTERNAL_ORIGINATOR_OVERRIDE="cli", ok=False)
        self.call(self.parent, *self.reserve_args, HC_TERMINAL_ID="other", ok=False)
        self.call("", *self.reserve_args, ok=False)
        self.call(self.parent, "reserve", "--codex", str(self.cli), "--sha256", "0" * 64, *VERIFIED, ok=False)
        job = self.reserve(bind=False)
        self.call(self.worker, "status", ok=False)
        self.bind(job, worker=self.parent, ok=False)
        self.call(self.worker, "bind", job, "--worker", self.worker, "--turn", self.turn, ok=False)
        self.bind(job)
        self.bind(job, worker=identifier(), ok=False)
        signal = self.signal_args(job)
        self.call(self.parent, *signal, ok=False)
        self.call(identifier(), *signal, ok=False)
        self.call(self.worker, *signal, CODEX_HOME=str(self.state / "other"), ok=False)
        self.call(self.worker, *self.signal_args(job, parent=identifier()), ok=False)
        self.call(self.worker, *self.signal_args(job, turn=identifier()), ok=False)
        self.call(self.worker, *self.signal_args(uuid.uuid4().hex), ok=False)
        self.call(self.worker, *self.signal_args(job, "arbitrary text"), ok=False)
        self.call(self.worker, *signal[:-1], "standard", ok=False)
        self.call(self.worker, *signal[:-1], "standard", "--speed", "fast", ok=False)
        self.call(self.worker, *signal[:-4], ok=False)
        self.call(self.worker, "close", job, "--reconciled", ok=False)
        self.assertFalse((self.state / "calls").exists())

    def test_conflicting_and_concurrent_claims(self):
        first, second = self.reserve(), self.reserve(bind=False)
        self.bind(second, turn=identifier(), ok=False)
        other, turn = identifier(), identifier()
        self.bind(second, worker=other, turn=turn)
        with ThreadPoolExecutor(max_workers=3) as pool:
            early = pool.submit(self.call, self.worker, *self.signal_args(first), ok=None)
            parallel = pool.submit(self.call, other, *self.signal_args(second, turn=turn))
            duplicate = pool.submit(self.call, self.worker, *self.signal_args(first, "blocked"), ok=None)
            self.assertEqual("accepted", parallel.result()["delivery"])
            requests = [early.result(), duplicate.result()]
            self.assertCountEqual([0, 2], [request.returncode for request in requests])
            self.assertIn("already claimed", "".join(request.stderr for request in requests))
        self.assertCountEqual([first, second], [args[3].split("job=")[1][:32] for args in self.records("calls")])
        self.assertEqual(2, len(self.call(self.parent, "status")))

    def test_early_signal_waits_for_parent_binding(self):
        job = self.reserve(bind=False)
        with (patch.dict(os.environ, self.env(self.worker), clear=True),
              patch.object(queue_wake, "time") as clock,
              contextlib.redirect_stdout(io.StringIO()) as output):
            clock.monotonic.side_effect = [0, 14.9, 15]
            clock.sleep.side_effect = lambda _: self.bind(job)
            self.assertEqual(0, queue_wake.main(["--state", str(self.state), "--host", "local",
                                                 *self.signal_args(job)]))
            clock.sleep.assert_called_once()
        self.assertEqual("accepted", json.loads(output.getvalue())["delivery"])
        self.assertEqual(1, len(self.records("calls")))

    def expire_signal(self, job, worker, turn):
        with (patch.dict(os.environ, self.env(worker), clear=True),
              patch.object(queue_wake, "time") as clock,
              contextlib.redirect_stderr(io.StringIO()) as errors):
            clock.monotonic.side_effect = [0, 15]
            with self.assertRaises(SystemExit):
                queue_wake.main(["--state", str(self.state), "--host", "local",
                                 *self.signal_args(job, turn=turn)])
            clock.sleep.assert_not_called()
            self.assertIn("did not bind", errors.getvalue())

    def test_late_binding_requires_native_reconciliation_and_cannot_signal(self):
        job = self.reserve(bind=False)
        self.expire_signal(job, self.worker, self.turn)
        self.expire_signal(job, self.worker, self.turn)
        result = self.bind(job, ok=None)
        self.assertEqual(1, result.returncode)
        self.assertIn("Reconcile native history", result.stderr)
        self.assertEqual("binding-timeout", json.loads(result.stdout)["delivery"])
        self.assertEqual("binding-timeout", self.call(self.parent, "status", job)["delivery"])
        self.call(self.worker, *self.signal_args(job), ok=False)
        self.bind(job, ok=False)
        self.call(self.parent, "close", job, "--reconciled")
        self.assertFalse((self.state / "calls").exists())

    def test_unrelated_timeouts_do_not_disable_verified_binding(self):
        job = self.reserve(bind=False)
        self.expire_signal(job, identifier(), self.turn)
        self.expire_signal(job, self.worker, identifier())
        self.expire_signal(self.reserve(bind=False), self.worker, self.turn)
        self.assertEqual("bound", self.bind(job)["delivery"])
        self.assertEqual("accepted", self.call(self.worker, *self.signal_args(job))["delivery"])
        self.assertEqual(1, len(self.records("calls")))

    def test_warning_and_uncertain_are_not_acknowledgements_or_retries(self):
        for flag, delivery in (("warn", "warning"), ("error", "uncertain")):
            self.turn = identifier()
            job = self.reserve()
            (self.state / flag).touch()
            result = self.call(self.worker, *self.signal_args(job), ok=flag == "warn")
            self.assertEqual(delivery, result["delivery"])
            self.assertEqual(0, self.call(self.parent, "status", job)["acknowledged"])
            self.call(self.worker, *self.signal_args(job), ok=False)
            self.call(self.parent, "close", job, ok=False)
            self.call(self.parent, "close", job, "--reconciled")
            self.bind(self.reserve(bind=False), ok=False)
            (self.state / flag).unlink()
        self.assertEqual(2, len(self.records("calls")))

    def test_timeout_and_changed_binary_do_not_allow_resend(self):
        for failure, state in ((subprocess.TimeoutExpired(["queue"], 15), "uncertain"),
                               (ValueError("CLI replaced"), "not-sent")):
            self.turn = identifier()
            job = self.reserve()
            with (patch.dict(os.environ, self.env(self.worker), clear=True),
                  patch.object(queue_wake, "verify_cli", side_effect=failure if state == "not-sent" else None),
                  patch.object(queue_wake.subprocess, "run", side_effect=failure) as send,
                  contextlib.redirect_stdout(io.StringIO())):
                self.assertEqual(1, queue_wake.main(["--state", str(self.state), "--host", "local",
                                                     *self.signal_args(job)]))
                self.assertEqual(state == "uncertain", send.called)
            self.assertEqual(state, self.call(self.parent, "status", job)["delivery"])
            self.call(self.worker, *self.signal_args(job), ok=False)
            self.call(self.parent, "close", job, "--reconciled")
        self.assertFalse((self.state / "calls").exists())

    def test_interrupted_claim_is_durable(self):
        job = self.reserve()
        with patch.dict(os.environ, self.env(self.worker), clear=True), patch.object(
            queue_wake.subprocess, "run", side_effect=KeyboardInterrupt
        ):
            with self.assertRaises(KeyboardInterrupt):
                queue_wake.main(["--state", str(self.state), "--host", "local", *self.signal_args(job)])
        self.assertEqual("sending", self.call(self.parent, "status", job)["delivery"])
        self.call(self.worker, *self.signal_args(job), ok=False)
        self.call(self.parent, "close", job, "--reconciled")
        self.assertFalse((self.state / "calls").exists())
