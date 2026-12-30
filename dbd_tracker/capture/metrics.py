"""Constant-space metrics; no images, window titles or player data."""
from collections import deque
from dataclasses import dataclass
import threading
import time


@dataclass(frozen=True, slots=True)
class CaptureMetrics:
    captured_frames: int
    recoveries: int
    discarded_frames: int
    watchdog_interrupts: int
    last_frame_age_ms: float | None
    last_interval_ms: float | None
    recent_fps: float | None
    delivery_p50_ms: float | None
    delivery_p95_ms: float | None
    read_p50_ms: float | None
    read_p95_ms: float | None


def _percentile(values, p):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[round((len(ordered) - 1) * p)]


class MetricCounter:
    def __init__(self):
        self._lock = threading.Lock()
        self._captured = self._recoveries = self._discarded = self._interrupted = 0
        self._last = self._interval = None
        self._times = deque(maxlen=240)
        self._latencies = deque(maxlen=240)
        self._reads = deque(maxlen=240)

    def captured(self, at):
        now = time.perf_counter_ns()
        with self._lock:
            self._captured += 1
            self._interval = None if self._last is None else (at - self._last) / 1e6
            self._last = at
            self._times.append(at)
            self._latencies.append(max(0, (now - at) / 1e6))

    def read_duration(self, ms):
        with self._lock:
            self._reads.append(ms)

    def reset_session(self):
        with self._lock:
            self._last = self._interval = None
            self._times.clear()

    def recovered(self):
        """Count recovery attempts, not guaranteed successful restarts."""
        with self._lock:
            self._recoveries += 1

    def interrupted(self):
        with self._lock:
            self._interrupted += 1

    def discarded(self):
        """Count supervisor rejections, not native callback throttling."""
        with self._lock:
            self._discarded += 1

    def snapshot(self):
        with self._lock:
            age = None if self._last is None else (time.perf_counter_ns() - self._last) / 1e6
            fps = None
            if len(self._times) >= 2 and self._times[-1] > self._times[0]:
                fps = (len(self._times) - 1) * 1e9 / (self._times[-1] - self._times[0])
            return CaptureMetrics(self._captured, self._recoveries, self._discarded, self._interrupted,
                                  age, self._interval, fps,
                                  _percentile(self._latencies, .5), _percentile(self._latencies, .95),
                                  _percentile(self._reads, .5), _percentile(self._reads, .95))
