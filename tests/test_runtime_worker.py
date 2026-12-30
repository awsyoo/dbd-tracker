import os
import threading
import time
import unittest
from types import SimpleNamespace
from PIL import Image

from dbd_tracker.capture_broker import CaptureBroker, CaptureCancelled
from dbd_tracker.runtime_worker import NativeWorker


def fake_loop(conn, buffer):
    while True:
        command = conn.recv()
        if command == "hang":
            time.sleep(60)
        elif command == "crash":
            os._exit(4)
        else:
            memoryview(buffer).cast("B")[0] += 1
            conn.send((True, os.getpid()))


def decode(pid, buffer):
    return pid, memoryview(buffer).cast("B")[0]


class WorkerRecoveryTests(unittest.TestCase):
    def test_timeout_and_child_crash_restart_without_reusing_stale_frame(self):
        worker = NativeWorker(fake_loop, "test", timeout=.2, startup_timeout=8)
        self.addCleanup(worker.close)
        first, count = worker.call("ok", size=1, decode=decode)
        self.assertEqual(count, 1)
        self.assertEqual(worker.call("ok", size=1, decode=decode), (first, 2))
        started = time.monotonic()
        with self.assertRaises(RuntimeError):
            worker.call("hang", size=1, decode=decode)
        self.assertLess(time.monotonic()-started, 3)
        second, count = worker.call("ok", size=1, decode=decode)
        self.assertEqual(count, 1)
        self.assertNotEqual(first, second)
        with self.assertRaises(RuntimeError):
            worker.call("crash", size=1, decode=decode)
        self.assertEqual(worker.call("ok", size=1, decode=decode)[1], 1)

    def test_busy_broker_does_not_hold_other_consumers_forever(self):
        entered, release = threading.Event(), threading.Event()
        def grab(**kwargs):
            entered.set()
            release.wait(5)
            return Image.new("RGB", (20, 20))
        broker = CaptureBroker(grab)
        self.addCleanup(broker.close)
        game = SimpleNamespace(bbox=(0, 0, 20, 20))
        thread = threading.Thread(target=broker.capture, args=(game,"map",game.bbox,lambda:True))
        thread.start()
        try:
            self.assertTrue(entered.wait(2))
            started = time.monotonic()
            with self.assertRaises(CaptureCancelled):
                broker.capture(game,"timers",game.bbox,lambda:True)
            self.assertLess(time.monotonic()-started, 2)
        finally:
            release.set()
            thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(broker.capture(game,"timers",game.bbox,lambda:True)[0].size,(20,20))
