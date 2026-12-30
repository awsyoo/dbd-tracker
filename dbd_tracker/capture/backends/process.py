"""Bounded shared-memory transport for native capture processes."""
import math
import multiprocessing
import sys

from dbd_tracker.capture.frame import CapturedPixels
from dbd_tracker.capture.window_manager import WindowStatus, probe_native


class CaptureBackendError(RuntimeError):
    pass


def run_native_session(connection, buffer, target, fps, session_type, *, allow_background):
    session = None
    try:
        if sys.platform != "win32":
            raise CaptureBackendError("Native capture requires Windows")
        import ctypes
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except (AttributeError, OSError):
            pass
        current = probe_native(target)
        allowed = (WindowStatus.AVAILABLE, WindowStatus.BACKGROUND) if allow_background else (WindowStatus.AVAILABLE,)
        if current.status not in allowed or current.target != target:
            raise CaptureBackendError("Window identity, visibility or geometry changed before startup")
        session = session_type(target, fps)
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


class IsolatedCaptureBackend:
    """The capture service is the sole owner of this session and child."""

    def __init__(self, fps=12, *, startup_timeout=4., ipc_slack=.25,
                 worker_target, name):
        if not all(math.isfinite(x) and x > 0 for x in (fps, startup_timeout, ipc_slack)):
            raise ValueError("Invalid capture timing limits")
        self.fps = fps
        self.startup_timeout = startup_timeout
        self.ipc_slack = ipc_slack
        self.worker_target = worker_target
        self.name = name
        self._process = self._connection = self._buffer = None
        self._broken = False

    @property
    def pid(self):
        return self._process.pid if self._process is not None else None

    def _receive(self, timeout):
        try:
            if not self._connection.poll(timeout):
                raise CaptureBackendError("capture worker did not respond")
            message = self._connection.recv()
            if message[0] == "error":
                raise CaptureBackendError("capture worker error: " + message[1])
            return message
        except (OSError, EOFError) as exc:
            raise CaptureBackendError("capture worker disconnected") from exc

    def open(self, target):
        if self._process is not None:
            raise CaptureBackendError("capture session already open")
        ctx = multiprocessing.get_context("spawn")
        self._buffer = ctx.RawArray("B", target.byte_count)
        parent, child = ctx.Pipe()
        process = ctx.Process(target=self.worker_target,
                              args=(child, self._buffer, target, self.fps),
                              name="dbd-" + self.name, daemon=True)
        self._connection = parent
        try:
            process.start()
            self._process = process
            child.close()
            if self._receive(self.startup_timeout) != ("ready",):
                raise CaptureBackendError("Invalid capture startup response")
            self._broken = False
        except BaseException:
            self._broken = True
            self.close()
            raise
        finally:
            child.close()

    def read(self, timeout):
        if not math.isfinite(timeout) or timeout < 0:
            raise ValueError("Invalid capture read timeout")
        if self._process is None or self._broken:
            raise CaptureBackendError("capture session unavailable")
        try:
            self._connection.send(("read", timeout))
            message = self._receive(timeout + self.ipc_slack)
            if self._broken:
                raise CaptureBackendError("capture worker interrupted")
            if message == ("empty",):
                return None
            if message[0] != "frame" or len(message) != 4:
                raise CaptureBackendError("Invalid capture frame response")
            return CapturedPixels(bytes(memoryview(self._buffer).cast("B")), message[1], message[2], message[3])
        except Exception:
            # No second request after a lost reply; the supervisor must reopen.
            self._broken = True
            raise

    def abort(self):
        """Watchdog interruption; only the supervisor joins/closes the child."""
        self._broken = True
        process = self._process
        if process is not None:
            try:
                if process.is_alive():
                    process.terminate()
            except (ValueError, OSError, AssertionError):
                # The owning supervisor may already be closing this process.
                pass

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
                raise CaptureBackendError("Cannot terminate capture worker")
            process.close()
            self._process = None
        self._buffer = None
