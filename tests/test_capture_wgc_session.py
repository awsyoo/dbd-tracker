import os
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from dbd_tracker.capture.frame import WindowTarget
from dbd_tracker.capture.backends.wgc import WGCCallbackSession, WGCBackend, CaptureBackendError


def _transport_worker_main(conn, buffer, target, fps):
    """Fake child with exactly the production transport protocol."""
    conn.send(("ready",))
    try:
        while True:
            message = conn.recv()
            if message[0] == "stop":
                return
            memoryview(buffer).cast("B")[:] = bytes([111]) * target.byte_count
            conn.send(("frame", time.perf_counter_ns(), time.time_ns(), time.monotonic_ns()))
    finally:
        conn.close()


def stall_worker_main(conn, buffer, target, fps):
    conn.send(("ready",))
    conn.recv()
    time.sleep(10)


def crash_worker_main(conn, buffer, target, fps):
    conn.send(("ready",))
    conn.recv()
    os._exit(3)


class CallbackSessionTests(unittest.TestCase):
    def test_reuses_exact_window_session_and_only_returns_new_callbacks(self):
        target = WindowTarget(42, 50, (-5, 4, -1, 7))
        callbacks = {}
        capture, control = Mock(), Mock()
        def event(fn):
            callbacks[fn.__name__] = fn
            return fn
        capture.event.side_effect = event
        capture.start_free_threaded.return_value = control
        control.is_finished.return_value = False
        factory = Mock(return_value=capture)
        raw = Mock()
        raw.convert_to_bgr.return_value.frame_buffer = np.full((3, 4, 3), 80, dtype=np.uint8)
        with patch.dict(sys.modules, {"windows_capture": SimpleNamespace(WindowsCapture=factory)}):
            session = WGCCallbackSession(target, fps=1000)
            session.open()
            try:
                callbacks["on_frame_arrived"](raw, control)
                first = session.read(.05)
                self.assertIsNotNone(first)
                self.assertEqual(len(first.rgb), target.byte_count)
                self.assertIsNone(session.read(.001))
                time.sleep(.003)
                callbacks["on_frame_arrived"](raw, control)
                second = session.read(.05)
                self.assertGreater(second.monotonic_ns, first.monotonic_ns)
                self.assertEqual(second.rgb, first.rgb)
                callbacks["on_closed"]()
                with self.assertRaises(CaptureBackendError):
                    session.read(.05)
            finally:
                session.close()
        factory.assert_called_once_with(window_hwnd=42, cursor_capture=False, draw_border=False)
        capture.start_free_threaded.assert_called_once()
        control.stop.assert_called_once()


class WGCProcessTests(unittest.TestCase):
    def setUp(self):
        self.target = WindowTarget(42, 50, (-5, 4, -1, 7))

    def backend(self, worker):
        return WGCBackend(worker_target=worker, startup_timeout=8, ipc_slack=.2)

    def test_shared_transport_reuses_child_and_shutdown(self):
        b = self.backend(_transport_worker_main)
        b.open(self.target)
        try:
            pid = b.pid
            first = b.read(.1)
            second = b.read(.1)
            self.assertEqual(first.rgb, bytes([111]) * self.target.byte_count)
            self.assertGreaterEqual(second.monotonic_ns, first.monotonic_ns)
            self.assertEqual(b.pid, pid)
        finally:
            b.close()
        self.assertIsNone(b.pid)
        b.close()

    def test_stalled_worker_terminated(self):
        b = self.backend(stall_worker_main)
        b.open(self.target)
        start = time.monotonic()
        try:
            with self.assertRaises(CaptureBackendError):
                b.read(.03)
        finally:
            b.close()
        self.assertLess(time.monotonic() - start, 2)
        self.assertIsNone(b.pid)

    def test_crashed_worker_terminated(self):
        b = self.backend(crash_worker_main)
        b.open(self.target)
        try:
            with self.assertRaises(CaptureBackendError):
                b.read(.1)
        finally:
            b.close()
        self.assertIsNone(b.pid)


if __name__ == "__main__":
    unittest.main()
