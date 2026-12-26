"""Use the Windows Shell's recycle-only operation with a per-item veto."""

import ctypes
import sys
from ctypes import POINTER, WINFUNCTYPE, byref, c_long, c_uint, c_void_p, c_wchar_p, cast
from pathlib import Path
from uuid import UUID


CLSID_FILE_OPERATION = UUID("3ad05575-8857-4850-9277-11b85bdb8e09").bytes_le
IID_FILE_OPERATION = UUID("947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8").bytes_le
IID_SHELL_ITEM = UUID("43826d1e-e718-42ee-bc55-a1e261c37bfe").bytes_le
IID_PROGRESS_SINK = UUID("04b0f1a7-9490-44bc-96e1-4296a31252e2").bytes_le
IID_UNKNOWN = UUID("00000000-0000-0000-c000-000000000046").bytes_le
FOFX_RECYCLEONDELETE = 0x00080000
FOFX_EARLYFAILURE = 0x00100000
FOF_NO_UI = 0x0614
TSF_DELETE_RECYCLE_IF_POSSIBLE = 0x80
SIGDN_FILESYSPATH = 0x80058000
E_ABORT = -2147467260
E_NOINTERFACE = -2147467262

ole32 = ctypes.OleDLL("ole32")
shell32 = ctypes.OleDLL("shell32")
free_string = ctypes.WinDLL("ole32").CoTaskMemFree
free_string.argtypes = (c_void_p,)
free_string.restype = None
uninitialize = ctypes.WinDLL("ole32").CoUninitialize
uninitialize.restype = None


def method(instance, index, *types):
    table = cast(instance, POINTER(POINTER(c_void_p))).contents
    return WINFUNCTYPE(c_long, c_void_p, *types)(table[index])


def invoke(instance, index, types, *args):
    result = method(instance, index, *types)(instance, *args)
    if result < 0:
        raise ctypes.WinError(result)


def item_path(item) -> Path:
    text = c_wchar_p()
    invoke(item, 5, (c_uint, POINTER(c_wchar_p)), SIGDN_FILESYSPATH, byref(text))
    try:
        return Path(text.value)
    finally:
        free_string(text)


class RecycleSink:
    """Implement IFileOperationProgressSink and reject a permanent delete before it starts."""

    def __init__(self):
        self.references = 1
        self.approved = False
        self.recycled = None
        self.error = None

        def callback(handler, *types):
            return WINFUNCTYPE(c_long, c_void_p, *types)(handler)

        def ignore(*args):
            return 0

        before_name = callback(ignore, c_uint, c_void_p, c_void_p)
        before_transfer = callback(ignore, c_uint, c_void_p, c_void_p, c_void_p)
        after_transfer = callback(ignore, c_uint, c_void_p, c_void_p, c_void_p, c_long, c_void_p)
        timer = callback(ignore)
        self.callbacks = (
            callback(self.query_interface, c_void_p, POINTER(c_void_p)),
            callback(self.add_ref), callback(self.release),
            callback(ignore), callback(ignore, c_long),
            before_name, callback(ignore, c_uint, c_void_p, c_void_p, c_long, c_void_p),
            before_transfer, after_transfer, before_transfer, after_transfer,
            callback(self.before_delete, c_uint, c_void_p),
            callback(self.after_delete, c_uint, c_void_p, c_long, c_void_p),
            before_name, callback(ignore, c_uint, c_void_p, c_void_p, c_void_p, c_uint, c_long, c_void_p),
            callback(ignore, c_uint, c_uint), timer, timer, timer,
        )
        self.table = (c_void_p * len(self.callbacks))(*(cast(fn, c_void_p) for fn in self.callbacks))
        self.interface = cast(self.table, c_void_p)

    def query_interface(self, this, iid, output):
        output[0] = None
        if ctypes.string_at(iid, 16) not in (IID_UNKNOWN, IID_PROGRESS_SINK):
            return E_NOINTERFACE
        output[0] = this
        self.add_ref(this)
        return 0

    def add_ref(self, this):
        self.references += 1
        return self.references

    def release(self, this):
        self.references -= 1
        return self.references

    def before_delete(self, this, flags, item):
        if not flags & TSF_DELETE_RECYCLE_IF_POSSIBLE:
            return E_ABORT
        self.approved = True
        return 0

    def after_delete(self, this, flags, item, result, recycled):
        if not self.approved or result < 0 or not recycled:
            self.error = OSError(f"Windows did not confirm recycling (HRESULT {result:#x})")
            return E_ABORT
        try:
            self.recycled = item_path(recycled)
        except (OSError, ValueError, TypeError) as error:
            self.error = error
            return E_ABORT
        return 0


def recycle(path: Path) -> Path:
    if sys.getwindowsversion() < (6, 2):
        raise OSError("Recycle-only operations require Windows 8 or newer")
    operation, item = c_void_p(), c_void_p()
    sink = RecycleSink()
    ole32.CoInitializeEx(None, 2)
    try:
        ole32.CoCreateInstance(CLSID_FILE_OPERATION, None, 1, IID_FILE_OPERATION, byref(operation))
        shell32.SHCreateItemFromParsingName(str(path), None, IID_SHELL_ITEM, byref(item))
        invoke(operation, 5, (c_uint,), FOFX_RECYCLEONDELETE | FOFX_EARLYFAILURE | FOF_NO_UI)
        invoke(operation, 18, (c_void_p, c_void_p), item, byref(sink.interface))
        invoke(operation, 21, ())
        aborted = c_long()
        invoke(operation, 22, (POINTER(c_long),), byref(aborted))
        if sink.error:
            raise sink.error
        if aborted.value or not sink.approved or sink.recycled is None:
            raise OSError(f"Windows did not complete the recycle operation for {path}")
        return sink.recycled
    finally:
        for instance in (item, operation):
            if instance:
                method(instance, 2)(instance)
        uninitialize()
