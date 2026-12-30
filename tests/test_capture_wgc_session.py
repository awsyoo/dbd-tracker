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


class ServiceProcessRecoveryTests(unittest.TestCase):
    def test_external_child_termination_recovers_without_service_restart(self):
        # Other GUI suites create Tk interpreters. Their cyclic garbage must
        # not be finalized by a service thread during this non-GUI process
        # test. Run the full assertion set in a fresh interpreter.
        from pathlib import Path
        import subprocess
        root=Path(__file__).resolve().parents[1]
        code=("import sys; sys.path.insert(0,'tests'); "
              "from test_capture_wgc_session import ServiceProcessRecoveryTests; "
              "ServiceProcessRecoveryTests()._assert_recovery()")
        result=subprocess.run([sys.executable,"-c",code],cwd=root,capture_output=True,text=True,timeout=45)
        self.assertEqual(result.returncode,0,result.stdout+"\n"+result.stderr)

    def _assert_recovery(self):
        from dbd_tracker.capture.service import CaptureService
        from dbd_tracker.capture.window_manager import WindowManager, Selection, WindowStatus
        from dbd_tracker.capture.adapter import CaptureAdapter
        import psutil

        target=WindowTarget(42, 50, (0,0,4,3))
        selected=Selection(WindowStatus.AVAILABLE,target)
        manager=WindowManager(lambda:selected,lambda _:selected)
        created=[]
        def factory():
            backend=WGCBackend(worker_target=_transport_worker_main,startup_timeout=8,ipc_slack=.2)
            created.append(backend)
            return backend
        service=CaptureService(manager,factory,fps=12,retry_delay=.05)
        adapter=CaptureAdapter(service)
        adapter.start()
        try:
            first=service.buffer.wait_latest(timeout=10)
            self.assertIsNotNone(first)
            pid=created[0].pid
            psutil.Process(pid).terminate()
            # Accepted F9 references survive a child failure even as the
            # ordinary latest-frame buffer is invalidated and repopulated.
            deadline=time.monotonic()+12
            new=None
            while time.monotonic()<deadline:
                candidate=service.buffer.wait_latest(timeout=.2,after=first.sequence)
                if candidate and candidate.generation!=first.generation:
                    new=candidate
                    break
            self.assertIsNotNone(new)
            self.assertGreater(service.metrics().recoveries,0)
            self.assertGreaterEqual(len(created),2)
            self.assertNotEqual(pid,created[-1].pid)
            self.assertEqual(first.image().getpixel((0,0)),(111,111,111))
        finally:
            self.assertTrue(adapter.close())
        self.assertTrue(all(b.pid is None for b in created))
