import threading
import time
import unittest
from unittest.mock import Mock

from dbd_tracker.capture.watchdog import CaptureWatchdog
from dbd_tracker.capture.service import CaptureService
from dbd_tracker.capture.frame import WindowTarget
from dbd_tracker.capture.window_manager import Selection, WindowManager, WindowStatus
from dbd_tracker.capture.replay import ReplayBackend


class WatchdogTests(unittest.TestCase):
    def test_expiration_interrupts_only_armed_backend_once(self):
        fired = threading.Event()
        backend = Mock()
        backend.abort.side_effect = fired.set
        counter = Mock()
        watchdog = CaptureWatchdog(counter)
        watchdog.start()
        try:
            with watchdog.guard(backend,.03,"read"):
                self.assertTrue(fired.wait(1))
                time.sleep(.05)
            backend.abort.assert_called_once()
            counter.assert_called_once()
            other=Mock()
            with watchdog.guard(other,.05,"read"):
                pass
            time.sleep(.08)
            other.abort.assert_not_called()
        finally:
            watchdog.close()

    def test_independent_watchdog_releases_blocked_read_and_supervisor_recovers(self):
        target=WindowTarget(42,50,(0,0,4,3))
        selected=Selection(WindowStatus.AVAILABLE,target)
        manager=WindowManager(lambda:selected,lambda _:selected)
        sessions=[]
        class Hung(ReplayBackend):
            ipc_slack=.01
            def __init__(self):
                super().__init__([bytes(36)],repeat=True)
                self.unblock=threading.Event()
            def read(self,timeout):
                if self.unblock.wait(3):
                    raise RuntimeError("aborted")
                raise TimeoutError("watchdog missed deadline")
            def abort(self):
                self.unblock.set()
        def factory():
            backend=Hung() if not sessions else ReplayBackend([bytes(36)],repeat=True)
            sessions.append(backend)
            return backend
        service=CaptureService(manager,factory,fps=20,retry_delay=.01)
        service.start()
        try:
            self.assertIsNotNone(service.buffer.wait_latest(timeout=2))
            self.assertTrue(sessions[0].closed)
            self.assertGreaterEqual(service.metrics().watchdog_interrupts,1)
            self.assertGreaterEqual(service.metrics().recoveries,1)
        finally:
            self.assertTrue(service.close())
