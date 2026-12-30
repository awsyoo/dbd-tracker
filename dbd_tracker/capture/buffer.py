"""A bounded, multi-consumer latest-frame buffer, not an analysis queue."""
from collections import deque
import math
import threading
import time

from dbd_tracker.capture.frame import Frame


class FrameBuffer:
    def __init__(self, capacity=3, max_bytes=96 * 1024 * 1024):
        if capacity < 1 or max_bytes < 1:
            raise ValueError("Invalid frame buffer limits")
        self.capacity = capacity
        self.max_bytes = max_bytes
        self._frames = deque()
        self._bytes = 0
        self._generation = 0
        self._target = None
        self._last_sequence = 0
        self._closed = False
        self._condition = threading.Condition()

    @property
    def size(self):
        with self._condition:
            return len(self._frames)

    @property
    def bytes_retained(self):
        with self._condition:
            return self._bytes

    def begin(self, target):
        """Start a new generation; readers can never see its predecessor."""
        with self._condition:
            self._generation += 1
            self._target = target if not self._closed else None
            self._frames.clear()
            self._bytes = 0
            self._condition.notify_all()
            return self._generation

    def invalidate(self):
        self.begin(None)

    def close(self):
        with self._condition:
            self._closed = True
            self._target = None
            self._frames.clear()
            self._bytes = 0
            self._condition.notify_all()

    def publish(self, frame: Frame):
        with self._condition:
            size = len(frame.pixels.rgb)
            if (self._closed or frame.generation != self._generation
                    or frame.target != self._target or frame.sequence <= self._last_sequence
                    or size > self.max_bytes
                    or (self._frames and frame.pixels.monotonic_ns <= self._frames[-1].pixels.monotonic_ns)):
                return False
            while self._frames and (len(self._frames) >= self.capacity or self._bytes + size > self.max_bytes):
                self._bytes -= len(self._frames.popleft().pixels.rgb)
            self._frames.append(frame)
            self._last_sequence = frame.sequence
            self._bytes += size
            self._condition.notify_all()
            return True

    def _latest(self, after, max_age, target, not_before_ns):
        if self._closed or not self._frames:
            return None
        frame = self._frames[-1]
        age = time.perf_counter_ns() - frame.pixels.monotonic_ns
        if (frame.sequence <= after or not 0 <= age <= max_age * 1_000_000_000
                or frame.pixels.monotonic_ns < not_before_ns
                or (target is not None and frame.target != target)):
            return None
        return frame

    def current(self, frame, *, max_age=.5):
        """Validate a borrowed frame without requiring it to be newest."""
        with self._condition:
            age = time.perf_counter_ns() - frame.pixels.monotonic_ns
            return (not self._closed and frame.generation == self._generation
                    and frame.target == self._target and 0 <= age <= max_age * 1e9)

    def latest(self, *, after=0, max_age=.5, target=None, not_before_ns=0):
        """Borrow the newest fresh frame; no image copy and no consumer queue."""
        if not math.isfinite(max_age) or max_age < 0:
            raise ValueError("Invalid frame freshness")
        with self._condition:
            return self._latest(after, max_age, target, not_before_ns)

    def wait_latest(self, *, timeout, after=0, max_age=.5, target=None, not_before_ns=0):
        """Bounded wait outside Tk. Holding the result pins this exact image.

        A F9 caller can set not_before_ns to the key event time. Pinning is
        ordinary reference ownership, not an unbounded queue owned by capture.
        """
        if not math.isfinite(timeout) or timeout < 0 or not math.isfinite(max_age) or max_age < 0:
            raise ValueError("Invalid frame wait or freshness")
        end = time.monotonic() + timeout
        with self._condition:
            while not self._closed:
                frame = self._latest(after, max_age, target, not_before_ns)
                if frame is not None:
                    return frame
                remaining = end - time.monotonic()
                if remaining <= 0:
                    break
                self._condition.wait(remaining)
            return None
