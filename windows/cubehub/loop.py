"""Timers and "run this on the main thread", on Qt's event loop. Same names as the GLib
functions of the Fedora version, so the modules shared with it read the same."""
from __future__ import annotations

import itertools

from PySide6.QtCore import QObject, Qt, QTimer, Signal

_ids = itertools.count(1)
_timers: dict[int, QTimer] = {}


class _Invoker(QObject):
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(lambda fn: fn(), Qt.ConnectionType.QueuedConnection)


_invoker = None


def init():
    """Once, on the main thread, after the QApplication is created."""
    global _invoker
    _invoker = _Invoker()


def idle_add(fn):
    """Runs `fn` on the main thread, a moment later. May be called from any thread."""
    if _invoker is not None:
        _invoker.call.emit(fn)


def timeout_add(ms: int, fn) -> int:
    """Calls `fn` every `ms` until it returns something false. Main thread only."""
    tid = next(_ids)
    timer = QTimer()
    timer.setInterval(max(1, int(ms)))

    def tick():
        keep = False
        try:
            keep = fn()
        finally:
            if not keep:
                source_remove(tid)
    timer.timeout.connect(tick)
    _timers[tid] = timer
    timer.start()
    return tid


def timeout_add_seconds(seconds: int, fn) -> int:
    return timeout_add(int(seconds * 1000), fn)


def source_remove(tid: int):
    timer = _timers.pop(tid, None)
    if timer is not None:
        timer.stop()
        timer.deleteLater()
