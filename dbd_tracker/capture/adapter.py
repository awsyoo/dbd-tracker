"""Bridge the existing recognition controllers to the single frame source.

Only this facade is passed to live GUI consumers. It does not own a native
capture API; consumers can borrow/crop immutable frames or pin a F9 snapshot.
"""
from dataclasses import dataclass
import threading
import time

from dbd_tracker.capture.frame import Frame, WindowTarget
from dbd_tracker.game_state.observations import FrameTime, FrameStamp
from dbd_tracker.capture.service import CaptureStatus
from dbd_tracker.capture.window_manager import WindowStatus
from dbd_tracker.capture_broker import CaptureCancelled
from dbd_tracker.performance_monitor import PerformanceMonitor
from dbd_tracker.recognition.preprocessing import FrameProcessor


_CONSUMERS = frozenset(("phase", "phase_visual", "maps", "timers", "streamers", "streamers_visual",
                        "streamers_background", "timeline", "scoreboard_watch", "map_watch"))


@dataclass(frozen=True)
class KeyCapture:
    at_ns: int
    target: WindowTarget | None
    pinned: Frame | None


class CaptureAdapter:
    def __init__(self, service, *, max_age=.3, timeout=.4, processor=None):
        self.service = service
        self.max_age, self.timeout = max_age, timeout
        self.monitor = PerformanceMonitor()
        self._lock = threading.Lock()
        self._last = {}
        self._deliveries = 0
        self._skipped = {}
        self._closed = threading.Event()
        self.processor = processor if processor is not None else FrameProcessor()

    def start(self):
        self.service.start()

    def find_window(self, require_foreground=True):
        selected = self.service.selection()
        if self._closed.is_set():
            return None
        if require_foreground:
            if (not selected.is_foreground or self.service.status != CaptureStatus.RUNNING
                    or self.service.buffer.latest(target=selected.target, max_age=self.max_age) is None):
                return None
        elif selected.status not in (WindowStatus.AVAILABLE, WindowStatus.BACKGROUND, WindowStatus.MINIMIZED):
            return None
        return selected.target

    def is_foreground(self, game):
        selected = self.service.selection()
        return selected.target == game and selected.is_foreground

    def background_ready(self, game):
        """The supervisor, not the Twitch setting, decides if a background
        window is currently capturable (e.g. WGC versus foreground-only GDI)."""
        selected = self.service.selection()
        return (not self._closed.is_set() and selected.target == game
                and selected.status == WindowStatus.AVAILABLE and not selected.is_foreground)

    def _valid(self, target, valid):
        selected = self.service.selection()
        return (not self._closed.is_set() and selected.status == WindowStatus.AVAILABLE
                and selected.target == target and valid())

    def frame(self, game, consumer, valid):
        if consumer not in _CONSUMERS:
            raise ValueError("Unknown capture consumer")
        end = time.perf_counter() + self.timeout
        while self._valid(game, valid):
            with self._lock:
                after = self._last.get(consumer, 0)
            remaining = end - time.perf_counter()
            if remaining <= 0:
                break
            frame = self.service.buffer.wait_latest(timeout=min(.05, remaining), after=after,
                                                    max_age=self.max_age, target=game)
            if frame is None:
                continue
            if not self._valid(game, valid) or not self.service.buffer.current(frame, max_age=self.max_age):
                break
            with self._lock:
                if frame.sequence <= self._last.get(consumer, 0):
                    continue
                previous = self._last.get(consumer)
                if previous is not None:
                    self._skipped[consumer] = self._skipped.get(consumer,0)+max(0,frame.sequence-previous-1)
                self._last[consumer] = frame.sequence
                return frame
        raise CaptureCancelled("No fresh game frame")

    def _image(self, frame, box, borrow_full):
        return self.processor.image(frame,box,borrow_full)

    def capture(self, game, consumer, box, valid, *, include_timestamp=False, borrow_full=False):
        started = time.perf_counter()
        frame = self.frame(game, consumer, valid)
        result = self._image(frame, box, borrow_full)
        if not self._valid(game, valid) or not self.service.buffer.current(frame, max_age=self.max_age):
            raise CaptureCancelled("Game window changed or frame expired")
        with self._lock:
            self._deliveries += 1
        measured = "streamers" if consumer == "streamers_background" else consumer
        self.monitor.capture(measured, False, (time.perf_counter() - started) * 1000)
        # No recognition consumer invokes a native capture.
        return (result, False, FrameTime(FrameStamp.from_frame(frame))) if include_timestamp else (result, False)

    def background_capture(self, game, valid):
        image, _, at = self.capture(game, "streamers_background", game.bbox, valid,
                                    include_timestamp=True, borrow_full=True)
        return image, at

    def watch(self, consumer, crop_region=None):
        target = self.find_window(require_foreground=True)
        if target is None:
            raise CaptureCancelled("No fresh foreground game frame")
        bounds = crop_region(target.bbox) if crop_region else target.bbox
        image, _, at = self.capture(target, consumer, bounds,
                                    lambda: self.find_window(require_foreground=True) == target,
                                    include_timestamp=True)
        return image, at

    def calibration_image(self, target):
        """Non-blocking fresh foreground snapshot for calibration views."""
        if target is None or self.find_window(require_foreground=True) != target:
            raise CaptureCancelled("Окно игры не активно или кадр недоступен / No fresh foreground game frame")
        frame = self.service.buffer.latest(target=target, max_age=self.max_age)
        if frame is None:
            raise CaptureCancelled("No fresh calibration frame")
        image = frame.image()
        if (self.find_window(require_foreground=True) != target
                or not self.service.buffer.current(frame, max_age=self.max_age)):
            raise CaptureCancelled("Game window changed or frame expired")
        return image

    def begin_key(self):
        """Pin the freshest game screenshot at the hotkey event, before OCR."""
        at_ns = time.perf_counter_ns()
        selection = self.service.selection()
        target = selection.target if selection.status == WindowStatus.AVAILABLE and selection.is_foreground else None
        pinned = (self.service.buffer.latest(target=target, max_age=.15)
                  if target is not None and not self._closed.is_set() else None)
        return KeyCapture(at_ns, target, pinned)

    def key_frame(self, request, timeout=1.2):
        if self._closed.is_set() or request.target is None:
            raise CaptureCancelled("No verified game window")
        if request.pinned is not None:
            return request.pinned
        # If no recently delivered frame was available, wait for the same
        # window only. Never switch a pending F9 request to a different HWND.
        end = time.perf_counter() + timeout
        while not self._closed.is_set():
            selection = self.service.selection()
            if selection.target != request.target or not selection.is_foreground:
                break
            remaining = end - time.perf_counter()
            if remaining <= 0:
                break
            frame = self.service.buffer.wait_latest(timeout=min(.05, remaining), target=request.target,
                                                    not_before_ns=request.at_ns, max_age=self.max_age)
            selection = self.service.selection()
            if frame is not None and selection.target == request.target and selection.is_foreground:
                return frame
        raise CaptureCancelled("No fresh frame for F9")

    def prune(self, blocked=False):
        latest = None if blocked else self.service.buffer.latest(max_age=self.max_age)
        self.processor.prune(latest.frame_id if latest is not None else None)

    def stats(self):
        with self._lock:
            deliveries = self._deliveries
            skipped = dict(self._skipped)
        return {"native_grabs": self.service.metrics().captured_frames,
                "shared_grabs": deliveries, "requests": deliveries,
                "consumer_skipped": skipped, "consumer_skipped_total":sum(skipped.values())}

    def close(self):
        self._closed.set()
        self.prune(True)
        return self.service.close()
