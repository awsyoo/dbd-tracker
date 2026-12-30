"""Persistent, exact-window WGC session in a supervised spawned child.

One immutable latest callback frame inside the native child. A single shared
RGB slot is transferred only on request; the parent copies it once, before
another request can overwrite it. No screenshots of the desktop are taken.
"""
import math
import threading
import time

from dbd_tracker.capture.frame import CapturedPixels
from dbd_tracker.capture.backends.process import CaptureBackendError, IsolatedCaptureBackend, run_native_session


class WGCCallbackSession:
    """Own exactly one WindowsCapture instance and retain only new callbacks."""

    def __init__(self, target, fps):
        if not math.isfinite(fps) or fps <= 0:
            raise ValueError("Invalid WGC frequency")
        self.target, self.period_ns = target, int(1e9 / fps)
        self._condition = threading.Condition()
        self._latest = None
        self._last_conversion = 0
        self._delivered = 0
        self._converting = False
        self._closed = False
        self._error = None
        self._control = None
        self._capture = None

    def open(self):
        from windows_capture import WindowsCapture
        from PIL import Image
        from dbd_tracker.window_capture import client_crop

        capture = WindowsCapture(window_hwnd=self.target.hwnd,
                                 cursor_capture=False, draw_border=False)
        self._capture = capture

        @capture.event
        def on_frame_arrived(frame, control):
            at, utc, legacy = time.perf_counter_ns(), time.time_ns(), time.monotonic_ns()
            with self._condition:
                if (self._closed or self._error or self._converting
                        or at - self._last_conversion < self.period_ns):
                    return
                self._converting = True
                self._last_conversion = at

            try:
                # WGC returns BGR; convert to RGB and normalize to client pixels.
                image = Image.fromarray(frame.convert_to_bgr().frame_buffer[:, :, ::-1].copy(), "RGB")
                image = client_crop(image, self.target)
                if image.size != (self.target.width, self.target.height):
                    raise CaptureBackendError("Client resized")
                pixels = CapturedPixels(image.tobytes(), at, utc, legacy)
                with self._condition:
                    if not self._closed:
                        self._latest = pixels
            except Exception as exc:
                with self._condition:
                    self._error = type(exc).__name__
            finally:
                with self._condition:
                    self._converting = False
                    self._condition.notify_all()

        @capture.event
        def on_closed():
            with self._condition:
                self._closed = True
                self._latest = None
                self._condition.notify_all()

        self._control = capture.start_free_threaded()

    def read(self, timeout):
        end = time.monotonic() + timeout
        with self._condition:
            while True:
                if self._closed or self._error:
                    raise CaptureBackendError(self._error or "WGC session closed")
                frame = self._latest
                if frame is not None and frame.monotonic_ns > self._delivered:
                    self._delivered = frame.monotonic_ns
                    return frame
                remaining = end - time.monotonic()
                if remaining <= 0:
                    return None
                self._condition.wait(remaining)

    def close(self):
        with self._condition:
            self._closed = True
            self._latest = None
            self._condition.notify_all()
        control, self._control = self._control, None
        try:
            if control is not None and not control.is_finished():
                control.stop()
        finally:
            self._capture = None


def _wgc_worker(connection, buffer, target, fps):
    run_native_session(connection, buffer, target, fps, WGCCallbackSession, allow_background=True)


class WGCBackend(IsolatedCaptureBackend):
    def __init__(self, fps=12, *, startup_timeout=4., ipc_slack=.25,
                 worker_target=_wgc_worker):
        super().__init__(fps, startup_timeout=startup_timeout, ipc_slack=ipc_slack,
                         worker_target=worker_target, name="wgc")
