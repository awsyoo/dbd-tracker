"""Persistent, exact-window WGC session in a supervised spawned child.

One immutable latest callback frame inside the native child. A single shared
RGB slot is transferred only on request; the parent copies it once, before
another request can overwrite it. No screenshots of the desktop are taken.
"""
import math
import multiprocessing
import sys
import threading
import time

from dbd_tracker.capture.frame import CapturedPixels
from dbd_tracker.capture.window_manager import WindowStatus, probe_native


class CaptureBackendError(RuntimeError):
    pass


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
    session = None
    try:
        if sys.platform != "win32":
            raise CaptureBackendError("WGC requires Windows")
        import ctypes
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except (AttributeError, OSError):
            pass
        current = probe_native(target)
        if current.status not in (WindowStatus.AVAILABLE, WindowStatus.BACKGROUND) or current.target != target:
            raise CaptureBackendError("Window identity or geometry changed before WGC startup")
        session = WGCCallbackSession(target, fps)
        session.open()
        connection.send(("ready",))
        while True:
            message = connection.recv()
            if message[0] == "stop":
                return
            if message[0] != "read":
                raise CaptureBackendError("Invalid capture command")
            pixels = session.read(message[1])
            if pixels is None:
                connection.send(("empty",))
                continue
            if len(pixels.rgb) != len(buffer):
                raise CaptureBackendError("Unexpected RGB size")
            memoryview(buffer).cast("B")[:] = pixels.rgb
            # Parent owns the slot until the next read command. No lock or
            # semaphore is shared with a potentially terminated native child.
            connection.send(("frame", pixels.monotonic_ns, pixels.utc_ns, pixels.legacy_monotonic_ns))
    except (EOFError, BrokenPipeError):
        pass
    except Exception as exc:
        try:
            connection.send(("error", type(exc).__name__))
        except (OSError, EOFError):
            pass
    finally:
        try:
            if session is not None:
                session.close()
        finally:
            connection.close()


class WGCBackend:
    """The capture service is the sole owner of this session and child."""

    def __init__(self, fps=12, *, startup_timeout=4., ipc_slack=.25,
                 worker_target=_wgc_worker):
        if not all(math.isfinite(x) and x > 0 for x in (fps, startup_timeout, ipc_slack)):
            raise ValueError("Invalid WGC timing limits")
        self.fps = fps
        self.startup_timeout = startup_timeout
        self.ipc_slack = ipc_slack
        self.worker_target = worker_target
        self._process = self._connection = self._buffer = None
        self._broken = False

    @property
    def pid(self):
        return self._process.pid if self._process is not None else None

    def _receive(self, timeout):
        try:
            if not self._connection.poll(timeout):
                raise CaptureBackendError("WGC worker did not respond")
            message = self._connection.recv()
            if message[0] == "error":
                raise CaptureBackendError("WGC worker error: " + message[1])
            return message
        except (OSError, EOFError) as exc:
            raise CaptureBackendError("WGC worker disconnected") from exc

    def open(self, target):
        if self._process is not None:
            raise CaptureBackendError("WGC session already open")
        ctx = multiprocessing.get_context("spawn")
        self._buffer = ctx.RawArray("B", target.byte_count)
        parent, child = ctx.Pipe()
        process = ctx.Process(target=self.worker_target,
                              args=(child, self._buffer, target, self.fps),
                              name="dbd-wgc", daemon=True)
        self._connection = parent
        try:
            process.start()
            self._process = process
            child.close()
            if self._receive(self.startup_timeout) != ("ready",):
                raise CaptureBackendError("Invalid WGC startup response")
            self._broken = False
        except BaseException:
            self._broken = True
            self.close()
            raise
        finally:
            child.close()

    def read(self, timeout):
        if not math.isfinite(timeout) or timeout < 0:
            raise ValueError("Invalid WGC read timeout")
        if self._process is None or self._broken:
            raise CaptureBackendError("WGC session unavailable")
        try:
            self._connection.send(("read", timeout))
            message = self._receive(timeout + self.ipc_slack)
            if message == ("empty",):
                return None
            if message[0] != "frame" or len(message) != 4:
                raise CaptureBackendError("Invalid WGC frame response")
            return CapturedPixels(bytes(memoryview(self._buffer).cast("B")), message[1], message[2], message[3])
        except Exception:
            # No second request after a lost reply; the supervisor must reopen.
            self._broken = True
            raise

    def close(self):
        connection, self._connection = self._connection, None
        process = self._process
        if connection is not None:
            try:
                if process is not None and process.is_alive() and not self._broken:
                    connection.send(("stop",))
            except (OSError, EOFError):
                pass
            finally:
                connection.close()
        if process is not None:
            process.join(.15)
            if process.is_alive():
                process.terminate()
                process.join(.3)
            if process.is_alive():
                process.kill()
                process.join(.3)
            if process.is_alive():
                # Fail closed rather than creating another native worker.
                raise CaptureBackendError("Cannot terminate WGC worker")
            process.close()
            self._process = None
        self._buffer = None
