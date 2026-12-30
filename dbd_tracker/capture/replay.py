"""In-memory deterministic replay and test source, no native capture."""
import time

from dbd_tracker.capture.frame import CapturedPixels


class ReplayBackend:
    def __init__(self, frames, *, repeat=False):
        self.frames = tuple(frames)
        if not self.frames:
            raise ValueError("Replay requires at least one frame")
        self.repeat = repeat
        self.index = 0
        self.closed = True

    def open(self, target):
        self.target = target
        self.index = 0
        self.closed = False

    def read(self, timeout):
        if self.closed:
            raise RuntimeError("Replay closed")
        if self.index >= len(self.frames):
            if not self.repeat:
                return None
            self.index = 0
        rgb = self.frames[self.index]
        self.index += 1
        return CapturedPixels(rgb, time.perf_counter_ns(), time.time_ns(), time.monotonic_ns())

    def close(self):
        self.closed = True
