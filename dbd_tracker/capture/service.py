"""Independent, bounded-frame capture supervisor.

A native backend must isolate blocking OS/driver calls in a killable process.
The service never calls OCR or Tk, and never hands out stale frames.
"""
from enum import Enum
import logging
import math
import threading
import time

from dbd_tracker.capture.buffer import FrameBuffer
from dbd_tracker.capture.frame import Frame
from dbd_tracker.capture.metrics import MetricCounter
from dbd_tracker.capture.watchdog import CaptureWatchdog
from dbd_tracker.capture.window_manager import Selection, WindowStatus

log = logging.getLogger("dbd_tracker.capture")


class CaptureStatus(str, Enum):
    STOPPED = "stopped"
    WAITING_WINDOW = "waiting_window"
    MINIMIZED = "minimized"
    BACKGROUND = "background"
    UNVERIFIED = "unverified"
    CONNECTING = "connecting"
    RUNNING = "running"
    RECOVERING = "recovering"
    STOPPING = "stopping"
    WAITING_FRAME = "waiting_frame"
    FAILED = "failed"


_STATUS = {WindowStatus.MISSING: CaptureStatus.WAITING_WINDOW,
           WindowStatus.MINIMIZED: CaptureStatus.MINIMIZED,
           WindowStatus.BACKGROUND: CaptureStatus.BACKGROUND,
           WindowStatus.UNVERIFIED: CaptureStatus.UNVERIFIED}


class CaptureService:
    def __init__(self, window_manager, backend_factory, *, fps=12, retry_delay=.5,
                 stall_timeout=2., max_frame_age=.5, buffer=None):
        if not all(math.isfinite(x) and x > 0 for x in (fps, retry_delay, stall_timeout, max_frame_age)):
            raise ValueError("Capture timing limits must be positive and finite")
        self.window_manager = window_manager
        self.backend_factory = backend_factory
        self.period = 1 / fps
        self.retry_delay = retry_delay
        self.stall_timeout = stall_timeout
        self.max_frame_age = max_frame_age
        self.buffer = buffer if buffer is not None else FrameBuffer()
        self._metrics = MetricCounter()
        self.watchdog = CaptureWatchdog(self._metrics.interrupted)
        self._stop = threading.Event()
        self._lifecycle = threading.Lock()
        self._status_lock = threading.Lock()
        self._status = CaptureStatus.STOPPED
        self._selection = Selection(WindowStatus.MISSING)
        self._thread = None
        self._sequence = 0
        self._cleanup_failed = False

    @property
    def status(self):
        with self._status_lock:
            return self._status

    def _set_status(self, value):
        with self._status_lock:
            if self._stop.is_set() and value not in (CaptureStatus.STOPPED, CaptureStatus.FAILED):
                self._status = CaptureStatus.STOPPING
            else:
                self._status = value

    def selection(self):
        """Read only the supervisor's latest verified window metadata."""
        with self._status_lock:
            return self._selection

    def _resolve(self):
        selection = self.window_manager.resolve()
        with self._status_lock:
            self._selection = selection
        return selection

    def metrics(self):
        return self._metrics.snapshot()

    def start(self):
        with self._lifecycle:
            if self._stop.is_set():
                raise RuntimeError("Capture service already closed")
            if self._thread is None:
                self.watchdog.start()
                self._thread = threading.Thread(target=self._run, name="dbd-capture", daemon=True)
                self._thread.start()

    def close(self, timeout=6):
        """Return False rather than claiming a stuck backend stopped."""
        with self._lifecycle:
            self._stop.set()
            self.buffer.close()
            thread = self._thread
        if thread is not None and thread.is_alive():
            self._set_status(CaptureStatus.STOPPING)
            thread.join(timeout)
            if thread.is_alive():
                return False
        self.watchdog.close()
        if self._cleanup_failed:
            self._set_status(CaptureStatus.FAILED)
            return False
        with self._status_lock:
            self._selection = Selection(WindowStatus.MISSING)
        self._set_status(CaptureStatus.STOPPED)
        return True

    def _run(self):
        backend = target = None
        generation = 0
        last_fresh = last_at = 0
        failures = 0
        healthy_since = 0.

        def disconnect():
            nonlocal backend, target, last_at
            self.buffer.invalidate()
            self._metrics.reset_session()
            target = None
            last_at = 0
            if backend is not None:
                with self.watchdog.guard(backend, 1.5, "close"):
                    backend.close()
                backend = None

        def recover(exc):
            nonlocal failures, healthy_since
            failures += 1
            healthy_since = 0.
            self._set_status(CaptureStatus.RECOVERING)
            self._metrics.recovered()
            log.warning("Capture session unavailable (%s); retrying", type(exc).__name__)
            # A backend that cannot close must not create another live session.
            disconnect()
            self._stop.wait(min(max(8., self.retry_delay), self.retry_delay * (2 ** min(failures - 1, 5))))

        try:
            while not self._stop.is_set():
                tick = time.monotonic()
                try:
                    selection = self._resolve()
                    if selection.status != WindowStatus.AVAILABLE:
                        if backend is not None:
                            disconnect()
                        self._set_status(_STATUS[selection.status])
                        self._stop.wait(min(.2, self.retry_delay))
                        continue
                    if target != selection.target:
                        if backend is not None:
                            disconnect()
                        target = selection.target
                        if target.byte_count > self.buffer.max_bytes:
                            raise ValueError("Target exceeds buffer budget")
                        self._set_status(CaptureStatus.CONNECTING)
                        generation = self.buffer.begin(target)
                        backend = self.backend_factory()
                        with self.watchdog.guard(backend, getattr(backend, "startup_timeout", 4.) + .75, "open"):
                            backend.open(target)
                        last_fresh = time.monotonic()
                    if self._stop.is_set():
                        break
                    read_started = time.perf_counter()
                    try:
                        with self.watchdog.guard(backend, self.period + getattr(backend, "ipc_slack", .25) + .5, "read"):
                            pixels = backend.read(timeout=self.period)
                    finally:
                        self._metrics.read_duration((time.perf_counter() - read_started) * 1000)
                    # Do not deliver data acquired across Alt+Tab, a resize,
                    # HWND reuse or minimization.
                    current = self._resolve()
                    if self._stop.is_set():
                        break
                    if current.status != WindowStatus.AVAILABLE or current.target != target:
                        self._metrics.discarded()
                        disconnect()
                        continue
                    if pixels is not None:
                        age = (time.perf_counter_ns() - pixels.monotonic_ns) / 1e9
                        if age < 0 or age > self.max_frame_age or pixels.monotonic_ns <= last_at:
                            self._metrics.discarded()
                        else:
                            self._sequence += 1
                            frame = Frame(self._sequence, generation, target, pixels)
                            if self.buffer.publish(frame):
                                last_at = pixels.monotonic_ns
                                last_fresh = time.monotonic()
                                self._metrics.captured(last_at)
                                self._set_status(CaptureStatus.RUNNING)
                                if not healthy_since:
                                    healthy_since = last_fresh
                                elif last_fresh - healthy_since >= 5.:
                                    failures = 0
                            else:
                                self._metrics.discarded()
                    silence = time.monotonic() - last_fresh
                    if silence >= self.max_frame_age:
                        self._set_status(CaptureStatus.WAITING_FRAME)
                    if silence >= self.stall_timeout:
                        raise TimeoutError("No fresh capture frames")
                except Exception as exc:
                    try:
                        recover(exc)
                    except Exception:
                        # Do not start another native session if teardown failed.
                        log.exception("Capture backend could not be closed")
                        break
                    continue
                self._stop.wait(max(0., self.period - (time.monotonic() - tick)))
        finally:
            try:
                disconnect()
            except Exception:
                self._cleanup_failed = True
                log.exception("Capture backend cleanup failed")
            finally:
                self.buffer.close()
                self.watchdog.close()
                self._set_status(CaptureStatus.FAILED if self._cleanup_failed else CaptureStatus.STOPPED)
