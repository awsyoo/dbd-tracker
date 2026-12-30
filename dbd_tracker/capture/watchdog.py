"""Independent native-operation deadline monitor.

The supervisor still owns all session start/close decisions. The watchdog can
interrupt an unresponsive native child, but never starts another session or
tries to kill a Python thread.
"""
from contextlib import contextmanager
import logging
import threading
import time

log = logging.getLogger("dbd_tracker.capture.watchdog")


class CaptureWatchdog:
    def __init__(self, on_interrupt=lambda: None):
        self.on_interrupt = on_interrupt
        self._condition = threading.Condition()
        self._armed = None
        self._closed = False
        self._thread = None

    def start(self):
        with self._condition:
            if self._thread is None and not self._closed:
                self._thread = threading.Thread(target=self._run, name="dbd-capture-watchdog", daemon=True)
                self._thread.start()

    @contextmanager
    def guard(self, backend, timeout, operation):
        if not callable(getattr(backend, "abort", None)):
            yield
            return
        token = object()
        with self._condition:
            if not self._closed:
                self._armed = (token, time.perf_counter() + timeout, backend.abort, operation)
                self._condition.notify_all()
        try:
            yield
        finally:
            with self._condition:
                if self._armed and self._armed[0] is token:
                    self._armed = None
                    self._condition.notify_all()

    def _run(self):
        while True:
            with self._condition:
                if self._closed:
                    return
                if self._armed is None:
                    self._condition.wait()
                    continue
                _, deadline, abort, name = self._armed
                remaining = deadline - time.perf_counter()
                if remaining > 0:
                    self._condition.wait(remaining)
                    continue
                # One interruption per arm. Only the supervisor opens another
                # process after it has confirmed the old one is terminated.
                self._armed = None
            try:
                self.on_interrupt()
                log.warning("Native capture operation exceeded deadline: %s", name)
                abort()
            except Exception:
                log.exception("Native capture interruption failed")

    def close(self):
        with self._condition:
            self._closed = True
            self._armed = None
            thread = self._thread
            self._condition.notify_all()
        if thread is not None and thread is not threading.current_thread():
            thread.join(.5)
