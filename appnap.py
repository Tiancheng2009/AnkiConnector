"""macOS App Nap control for the "macos_power_saving" setting.

With power saving on (the macOS default) the system may nap Anki while it is in the background,
which makes the assistant's requests slow. Turning it off holds an NSProcessInfo activity that keeps
Anki responsive but still lets the Mac sleep. It lasts only while Anki runs; nothing is stored.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import sys

# NSActivityUserInitiatedAllowingIdleSystemSleep: no App Nap, but idle system sleep still allowed.
_OPTIONS = 0x00FFFFFF & ~(1 << 20)
_activity: int | None = None


def _runtime() -> tuple[ctypes.CDLL, int]:
    objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
    ctypes.cdll.LoadLibrary(ctypes.util.find_library("Foundation"))
    for fn in (objc.objc_getClass, objc.sel_registerName):
        fn.restype, fn.argtypes = ctypes.c_void_p, [ctypes.c_char_p]
    return objc, ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value


def _send(address: int, restype, *argtypes):
    # objc_msgSend needs an exact prototype per call shape (required on Apple Silicon).
    return ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes)(address)


def apply(power_saving: bool) -> str:
    """Allow (True) or prevent (False) App Nap for Anki; returns a status line."""
    global _activity
    if sys.platform != "darwin":
        return "not macOS; setting ignored"
    objc, send = _runtime()
    sel = objc.sel_registerName
    vp = ctypes.c_void_p
    info = _send(send, vp)(objc.objc_getClass(b"NSProcessInfo"), sel(b"processInfo"))
    if power_saving:
        if _activity:
            _send(send, None, vp)(info, sel(b"endActivity:"), _activity)
            _send(send, None)(_activity, sel(b"release"))
            _activity = None
        return "power saving on (macOS may nap Anki in the background)"
    if not _activity:
        reason = _send(send, vp, ctypes.c_char_p)(objc.objc_getClass(b"NSString"), sel(b"stringWithUTF8String:"),
                                                  b"Answering AI assistant requests")
        activity = _send(send, vp, ctypes.c_uint64, vp)(info, sel(b"beginActivityWithOptions:reason:"), _OPTIONS, reason)
        _activity = _send(send, vp)(activity, sel(b"retain"))
    return "power saving off (Anki stays responsive in the background)"
