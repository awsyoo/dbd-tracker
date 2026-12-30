"""Immutable, client-relative RGB frames shared by reference inside Tracker."""
from dataclasses import dataclass, field
import time
from uuid import uuid4

MAX_FRAME_BYTES = 128 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class WindowTarget:
    hwnd: int
    pid: int
    bbox: tuple[int, int, int, int]
    title: str = field(default="", compare=False)

    def __post_init__(self):
        if self.hwnd <= 0 or self.pid <= 0 or self.width <= 0 or self.height <= 0:
            raise ValueError("Invalid window identity or client bounds")
        if self.byte_count > MAX_FRAME_BYTES:
            raise ValueError("Window exceeds capture memory limit")

    @property
    def width(self):
        return self.bbox[2] - self.bbox[0]

    @property
    def height(self):
        return self.bbox[3] - self.bbox[1]

    @property
    def byte_count(self):
        return self.width * self.height * 3


@dataclass(frozen=True, slots=True)
class CapturedPixels:
    rgb: bytes
    monotonic_ns: int  # perf_counter_ns: high-resolution shared clock on Windows Python 3.12
    utc_ns: int
    legacy_monotonic_ns: int | None = None

    def __post_init__(self):
        if not isinstance(self.rgb, bytes) or self.monotonic_ns <= 0 or self.utc_ns <= 0:
            raise ValueError("Expected immutable RGB bytes and valid timestamps")
        if self.legacy_monotonic_ns is None:
            # Compatibility for synthetic sources; native backends stamp both
            # clocks at acquisition. perf_counter and monotonic have different
            # epochs on Windows Python 3.12.
            legacy = time.monotonic_ns() - (time.perf_counter_ns() - self.monotonic_ns)
            object.__setattr__(self, "legacy_monotonic_ns", legacy)


@dataclass(frozen=True, slots=True)
class Frame:
    sequence: int
    generation: int
    target: WindowTarget
    pixels: CapturedPixels
    frame_id: str = field(default_factory=lambda: uuid4().hex)

    def __post_init__(self):
        if self.sequence <= 0 or self.generation <= 0:
            raise ValueError("Invalid frame sequence or generation")
        if len(self.pixels.rgb) != self.target.byte_count:
            raise ValueError("RGB byte count does not match client dimensions")

    @property
    def captured_at(self):
        """Compatible with existing consumers' time.monotonic() timestamps."""
        return self.pixels.legacy_monotonic_ns / 1_000_000_000

    @property
    def resolution(self):
        return self.target.width, self.target.height

    def image(self, bounds=None):
        """Create an independent Pillow image only for the requested region.

        Bounds use the same screen coordinates as the existing recognizers.
        Full-frame consumers share the immutable RGB bytes and explicitly
        convert at the boundary to code that expects a mutable Pillow image.
        """
        from PIL import Image

        if bounds is None or bounds == self.target.bbox:
            return Image.frombytes("RGB", self.resolution, self.pixels.rgb)
        left, top, right, bottom = bounds
        x, y, x2, y2 = self.target.bbox
        if not (x <= left < right <= x2 and y <= top < bottom <= y2):
            raise ValueError("Crop must be inside the captured client")
        stride = self.target.width * 3
        a, b = (left - x) * 3, (right - x) * 3
        view = memoryview(self.pixels.rgb)
        data = b"".join(view[row * stride + a:row * stride + b]
                        for row in range(top - y, bottom - y))
        return Image.frombytes("RGB", (right - left, bottom - top), data)
