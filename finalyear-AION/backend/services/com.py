"""COM set-up for worker threads.

Each thread that uses Windows COM (audio, brightness, the app list, voices)
initialises it once and keeps it for the life of the thread. COM is never
uninitialised while objects may still exist: releasing a COM object after
CoUninitialize crashes the whole process (access violation).
"""

from __future__ import annotations

import threading

_local = threading.local()


def ensure_com() -> None:
    if getattr(_local, "ready", False):
        return
    import pythoncom  # type: ignore

    pythoncom.CoInitialize()
    _local.ready = True
