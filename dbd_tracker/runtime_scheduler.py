"""Serial owner of game state, independent of any desktop event loop."""
from concurrent.futures import Future
import heapq
import itertools
import logging
import threading
import time

LOG = logging.getLogger("dbd_tracker.runtime")


class RuntimeScheduler:
    def __init__(self, screen_size=lambda: (1920, 1080)):
        self.screen_size = screen_size
        self._cv = threading.Condition()
        self._heap = []
        self._cancelled = set()
        self._tokens = itertools.count(1)
        self._closed = False
        self._owner = None
        self._thread = threading.Thread(target=self._run, name="dbd-core-owner", daemon=True)
        self._thread.start()

    def after(self, delay, callback):
        with self._cv:
            if self._closed:
                raise RuntimeError("Runtime stopped")
            token = next(self._tokens)
            heapq.heappush(self._heap, (time.monotonic() + max(0, delay) / 1000, token, callback))
            self._cv.notify()
            return token

    def after_cancel(self, token):
        with self._cv:
            self._cancelled.add(token)
            self._cv.notify()

    def winfo_screenwidth(self):
        return self.screen_size()[0]

    def winfo_screenheight(self):
        return self.screen_size()[1]

    def submit(self, callback):
        result = Future()
        def execute():
            if not result.set_running_or_notify_cancel():
                return
            try:
                result.set_result(callback())
            except BaseException as exc:
                result.set_exception(exc)
        if threading.get_ident() == self._owner:
            execute()
        else:
            try:
                self.after(0, execute)
            except RuntimeError as exc:
                result.set_exception(exc)
        return result

    def _run(self):
        self._owner = threading.get_ident()
        while True:
            with self._cv:
                while not self._closed:
                    if not self._heap:
                        self._cv.wait()
                        continue
                    deadline, token, callback = self._heap[0]
                    if token in self._cancelled:
                        heapq.heappop(self._heap)
                        self._cancelled.discard(token)
                        continue
                    remaining = deadline - time.monotonic()
                    if remaining > 0:
                        self._cv.wait(remaining)
                        continue
                    heapq.heappop(self._heap)
                    break
                else:
                    return
            try:
                callback()
            except Exception:
                LOG.exception("Core callback failed")

    def close(self, timeout=5):
        with self._cv:
            self._closed = True
            self._heap.clear()
            self._cancelled.clear()
            self._cv.notify_all()
        if threading.get_ident() != self._owner:
            self._thread.join(timeout)
        return not self._thread.is_alive()
