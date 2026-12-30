import threading
import time
import unittest

from dbd_tracker.capture.buffer import FrameBuffer
from dbd_tracker.capture.frame import CapturedPixels, Frame, WindowTarget
from dbd_tracker.capture.service import CaptureService, CaptureStatus
from dbd_tracker.capture.window_manager import GameWindow, Selection, WindowManager, WindowStatus, verified_game
from dbd_tracker.capture.replay import ReplayBackend


def target(hwnd=1, pid=2, bbox=(-10, 20, -6, 23)):
    return WindowTarget(hwnd, pid, bbox, "Dead by Daylight")


def pixels(t, value=123, at=None):
    return CapturedPixels(bytes([value]) * (t.width * t.height * 3),
                          time.perf_counter_ns() if at is None else at, time.time_ns())


def wait_until(predicate, timeout=2):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(.005)
    return False


class FrameBufferTests(unittest.TestCase):
    def setUp(self):
        self.target = target()
        self.buffer = FrameBuffer(capacity=3, max_bytes=150)
        self.generation = self.buffer.begin(self.target)
        self.base_at = time.perf_counter_ns() - 100_000_000

    def publish(self, seq, at=None):
        f = Frame(seq, self.generation, self.target, pixels(self.target, seq, self.base_at + seq * 1000 if at is None else at))
        self.assertTrue(self.buffer.publish(f))
        return f

    def test_latest_drops_old_frames_and_shares_a_reference(self):
        pinned = self.publish(1)
        for seq in range(2, 9):
            self.publish(seq)
        self.assertEqual(self.buffer.size, 3)
        self.assertEqual(self.buffer.latest(after=1).sequence, 8)
        self.assertIs(self.buffer.latest(), self.buffer.latest())
        self.assertEqual(pinned.pixels.rgb[0], 1)
        self.assertIsNone(self.buffer.latest(after=8))
        self.assertEqual(self.buffer.latest().image().size, (4, 3))
        self.assertEqual(self.buffer.latest().image(bounds=(-9, 21, -7, 23)).size, (2, 2))

    def test_stale_or_wrong_generation_never_available(self):
        self.publish(1, time.perf_counter_ns() - 2_000_000_000)
        self.assertIsNone(self.buffer.latest(max_age=.1))
        self.buffer.begin(target(hwnd=3))
        self.assertFalse(self.buffer.publish(Frame(2, self.generation, self.target, pixels(self.target))))
        self.assertIsNone(self.buffer.latest())

    def test_byte_budget_and_strict_order(self):
        b = FrameBuffer(capacity=3, max_bytes=40)
        generation = b.begin(self.target)
        f = Frame(1, generation, self.target, pixels(self.target, at=self.base_at))
        self.assertTrue(b.publish(f))
        self.assertFalse(b.publish(f))
        self.assertTrue(b.publish(Frame(2, generation, self.target, pixels(self.target, at=self.base_at + 1))))
        self.assertEqual(b.size, 1)
        self.assertEqual(b.bytes_retained, 36)

    def test_wait_is_bounded_and_close_wakes_waiter(self):
        self.assertIsNone(self.buffer.wait_latest(timeout=.01))
        done = threading.Event()
        result = []
        def read():
            result.append(self.buffer.wait_latest(timeout=5))
            done.set()
        worker = threading.Thread(target=read, daemon=True)
        worker.start()
        self.buffer.close()
        self.assertTrue(done.wait(.5))
        self.assertEqual(result, [None])
        worker.join()

    def test_wait_can_pin_frame_after_key_event(self):
        old = self.publish(1)
        event_ns = old.pixels.monotonic_ns + 1
        self.assertIsNone(self.buffer.wait_latest(timeout=.01, not_before_ns=event_ns))
        new = self.publish(2)
        self.assertIs(self.buffer.wait_latest(timeout=.01, not_before_ns=event_ns), new)
        self.buffer.invalidate()
        self.assertEqual(old.pixels.rgb[0], 1)
        self.assertEqual(new.pixels.rgb[0], 2)

    def test_legacy_time_has_its_own_clock_domain(self):
        frame = Frame(1, self.generation, self.target,
                      CapturedPixels(bytes(36), 100, 200, 3000000000))
        self.assertEqual(frame.captured_at, 3.)

    def test_frame_and_pixel_validation(self):
        with self.assertRaises(ValueError):
            Frame(1, self.generation, self.target, CapturedPixels(b"x", 1, 1))
        with self.assertRaises(ValueError):
            WindowTarget(1, 2, (10, 0, 0, 5), "bad")
        with self.assertRaises(ValueError):
            self.publish(1).image(bounds=(-20, 20, -6, 23))


class WindowManagerTests(unittest.TestCase):
    def test_background_policy_minimize_reopen_and_geometry(self):
        current = [Selection(WindowStatus.AVAILABLE, target())]
        manager = WindowManager(lambda: current[0], lambda old: current[0], refresh_interval=0)
        self.assertEqual(manager.resolve().target, target())
        current[0] = Selection(WindowStatus.BACKGROUND, target())
        self.assertEqual(manager.resolve().status, WindowStatus.BACKGROUND)
        current[0] = Selection(WindowStatus.MINIMIZED, target())
        self.assertEqual(manager.resolve().status, WindowStatus.MINIMIZED)
        current[0] = Selection(WindowStatus.AVAILABLE, target(pid=99, bbox=(0, 0, 8, 8)))
        self.assertEqual(manager.resolve().target.pid, 99)
        current[0] = Selection(WindowStatus.MISSING)
        self.assertIsNone(manager.resolve().target)

    def test_verified_window_rejects_title_only_and_launcher(self):
        good = GameWindow(1, "Dead by Daylight", "UnrealWindow",
                          r"C:\Game\DeadByDaylight-Win64-Shipping.exe", (0, 0, 1920, 1080), 22)
        from dataclasses import replace
        self.assertTrue(verified_game(good))
        for bad in (replace(good, executable=""), replace(good, executable="notepad.exe"),
                    replace(good, pid=0), replace(good, window_class="Launcher")):
            self.assertFalse(verified_game(bad))

    def test_background_is_explicit(self):
        background = Selection(WindowStatus.BACKGROUND, target())
        probe = lambda _: background
        manager = WindowManager(lambda: background, probe, allow_background=True, refresh_interval=0)
        self.assertEqual(manager.resolve().status, WindowStatus.AVAILABLE)


class CaptureServiceTests(unittest.TestCase):
    def setUp(self):
        self.window = Selection(WindowStatus.AVAILABLE, target())
        self.manager = WindowManager(lambda: self.window, lambda _: self.window, refresh_interval=0)
        self.backends = []
        self.service = None

    def factory(self):
        b = ReplayBackend([bytes([50]) * 36], repeat=True)
        self.backends.append(b)
        return b

    def start(self, factory=None):
        self.service = CaptureService(self.manager, factory or self.factory,
                                      fps=20, retry_delay=.02, stall_timeout=.2)
        self.service.start()
        return self.service

    def tearDown(self):
        if self.service:
            self.assertTrue(self.service.close())

    def test_one_session_consumers_do_not_grab_and_pin_survives_eviction(self):
        s = self.start()
        first = s.buffer.wait_latest(timeout=1)
        self.assertIsNotNone(first)
        self.assertTrue(wait_until(lambda: s.buffer.latest(after=first.sequence) is not None))
        self.assertEqual(len(self.backends), 1)
        self.assertGreater(s.metrics().captured_frames, 1)
        self.assertEqual(first.pixels.rgb[0], 50)
        self.assertTrue(s.close())
        self.assertTrue(self.backends[0].closed)

    def test_minimize_clears_buffer_and_restore_starts_new_generation(self):
        s = self.start()
        first = s.buffer.wait_latest(timeout=1)
        self.assertIsNotNone(first)
        self.window = Selection(WindowStatus.MINIMIZED, target())
        self.assertTrue(wait_until(lambda: s.status == CaptureStatus.MINIMIZED))
        self.assertIsNone(s.buffer.latest())
        self.window = Selection(WindowStatus.AVAILABLE, target(pid=35))
        second = s.buffer.wait_latest(after=first.sequence, timeout=1)
        self.assertIsNotNone(second)
        self.assertEqual(second.target.pid, 35)
        self.assertGreater(second.generation, first.generation)
        self.assertEqual(len(self.backends), 2)

    def test_crash_recovery_and_unchanged_pixels_not_a_stall(self):
        class Broken(ReplayBackend):
            def read(self, timeout):
                raise RuntimeError("backend lost")
        def factory():
            if not self.backends:
                b = Broken([b""], repeat=True)
                self.backends.append(b)
                return b
            return self.factory()
        s = self.start(factory)
        first = s.buffer.wait_latest(timeout=1)
        self.assertIsNotNone(first)
        self.assertTrue(self.backends[0].closed)
        self.assertTrue(wait_until(lambda: s.buffer.latest(after=first.sequence) is not None))
        self.assertGreaterEqual(s.metrics().recoveries, 1)
        time.sleep(.26)
        self.assertEqual(len(self.backends), 2)

    def test_no_fresh_frames_relaunches_without_returning_old_image(self):
        def factory():
            if not self.backends:
                b = ReplayBackend([bytes([22]) * 36], repeat=False)
                self.backends.append(b)
                return b
            return self.factory()
        s = self.start(factory)
        first = s.buffer.wait_latest(timeout=1)
        self.assertIsNotNone(first)
        self.assertTrue(wait_until(lambda: len(self.backends) >= 2))
        latest = s.buffer.wait_latest(after=first.sequence, timeout=1)
        self.assertIsNotNone(latest)
        self.assertGreater(latest.generation, first.generation)
        self.assertEqual(latest.pixels.rgb[0], 50)

    def test_failed_cleanup_never_opens_a_second_session(self):
        class Unclosable(ReplayBackend):
            def read(self, timeout):
                raise RuntimeError("stalled")
            def close(self):
                raise RuntimeError("cannot stop")
        def factory():
            b = Unclosable([b""], repeat=True)
            self.backends.append(b)
            return b
        s = self.start(factory)
        try:
            self.assertTrue(wait_until(lambda: s.status == CaptureStatus.FAILED))
            self.assertEqual(len(self.backends), 1)
            self.assertFalse(s.close())
        finally:
            self.service = None

    def test_window_change_during_read_never_publishes_old_frame(self):
        entered = threading.Event()
        release = threading.Event()
        class Delayed(ReplayBackend):
            def read(self, timeout):
                entered.set()
                release.wait(.5)
                return super().read(timeout)
        def factory():
            b = Delayed([bytes([100]) * 36], repeat=True)
            self.backends.append(b)
            return b
        s = self.start(factory)
        self.assertTrue(entered.wait(1))
        self.window = Selection(WindowStatus.MISSING)
        release.set()
        self.assertTrue(wait_until(lambda: s.status == CaptureStatus.WAITING_WINDOW))
        self.assertIsNone(s.buffer.latest())


if __name__ == "__main__":
    unittest.main()
