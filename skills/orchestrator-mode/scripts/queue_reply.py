"""Observe the exact new acknowledgment in a verified CLI parent's session."""

from __future__ import annotations

import ctypes
import json
import os
import select
import sys
import time
from contextlib import contextmanager

from queue_wake import identity


@contextmanager
def file_changes(path, stream):
    """Arm before sending. Read appended records before each blocking wait."""
    if os.name == "nt":
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        watch = kernel.FindFirstChangeNotificationW
        watch.argtypes = [wintypes.LPCWSTR, wintypes.BOOL, wintypes.DWORD]
        watch.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.FindNextChangeNotification.argtypes = [wintypes.HANDLE]
        kernel.FindCloseChangeNotification.argtypes = [wintypes.HANDLE]
        handle = watch(str(path.parent), False, 0x08 | 0x10)
        if handle == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())

        def wait(seconds):
            result = kernel.WaitForSingleObject(handle, int(seconds * 1000))
            if result == 258:
                return False
            if result or not kernel.FindNextChangeNotification(handle):
                raise ctypes.WinError(ctypes.get_last_error())
            return True

        try:
            yield wait
        finally:
            kernel.FindCloseChangeNotification(handle)
    elif sys.platform.startswith("linux"):
        libc = ctypes.CDLL(None, use_errno=True)
        fd = libc.inotify_init1(os.O_CLOEXEC)
        if fd < 0:
            raise OSError(ctypes.get_errno(), "inotify_init1 failed")

        def wait(seconds):
            if not select.select([fd], [], [], seconds)[0]:
                return False
            os.read(fd, 65536)
            return True

        try:
            if libc.inotify_add_watch(fd, os.fsencode(path), 0x02) < 0:
                raise OSError(ctypes.get_errno(), "Cannot watch CLI session")
            yield wait
        finally:
            os.close(fd)
    elif hasattr(select, "kqueue"):
        with select.kqueue() as events:
            change = select.kevent(stream.fileno(), filter=select.KQ_FILTER_VNODE,
                                    flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                                    fflags=select.KQ_NOTE_WRITE)
            events.control([change], 0)
            yield lambda seconds: bool(events.control(None, 1, seconds))
    else:
        raise RuntimeError("Local CLI session notifications unavailable")


def read_reply(stream, wait, previous, notice, receipt, timeout):
    deadline = time.monotonic() + timeout
    reply_turn = None
    pending = b""
    while True:
        for line in stream:
            pending += line
            if not pending.endswith(b"\n"):
                break
            record = json.loads(pending)
            pending = b""
            if record.get("type") != "event_msg":
                continue
            event = record["payload"]
            item = event.get("item") or {}
            turn = event.get("turn_id")
            if event["type"] == "item_completed" and item.get("type") == "UserMessage":
                parts = item["content"]
                if len(parts) == 1 and parts[0].get("text") == notice:
                    if reply_turn or turn == previous:
                        raise RuntimeError("Ambiguous notice turn")
                    reply_turn = identity(turn)
                elif reply_turn and turn == reply_turn:
                    raise RuntimeError("Additional input during acknowledgment")
            if not reply_turn or turn != reply_turn:
                continue
            if event["type"] == "turn_aborted":
                raise RuntimeError("Parent interrupted")
            if event["type"] == "task_complete":
                if event.get("last_agent_message") != f"ACK {receipt}":
                    raise RuntimeError("Parent acknowledgment missing or mismatched")
                return reply_turn
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not wait(remaining):
            raise TimeoutError("Parent acknowledgment unconfirmed")
