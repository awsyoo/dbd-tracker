"""Historical one-shot WGC, solely for comparative developer diagnostics."""
import time

from dbd_tracker.capture.frame import CapturedPixels
from dbd_tracker.capture.window_manager import probe_native, WindowStatus
from dbd_tracker.window_capture import capture_window


class LegacyWGCProbe:
    def __init__(self, *, background=False):
        self.target = None
        self.background = background

    def open(self, target):
        self.target = target

    def read(self, timeout):
        # The old mechanism created a fresh child/session per request.
        # Preserve its historical timeout rather than prematurely timing it out
        # at the new service's target frame period.
        target = self.target

        def valid():
            selection = probe_native(target)
            return selection.target == target and (selection.status == WindowStatus.AVAILABLE
                    or self.background and selection.status == WindowStatus.BACKGROUND)

        image, legacy_at = capture_window(target, valid, timeout=3.5)
        now = time.perf_counter_ns()
        legacy_now = time.monotonic_ns()
        age = max(0, legacy_now - round(legacy_at * 1e9))
        return CapturedPixels(image.tobytes(), now-age, time.time_ns()-age, round(legacy_at*1e9))

    def close(self):
        self.target = None
