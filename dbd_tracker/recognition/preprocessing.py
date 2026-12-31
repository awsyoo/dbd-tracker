"""Share deterministic preparation of the same immutable captured frame."""
from collections import OrderedDict
from dataclasses import dataclass
import threading

from PIL import Image, ImageOps

from dbd_tracker.recognition.metrics import Counters
from dbd_tracker.recognition.regions import checked_box


@dataclass(frozen=True, slots=True)
class Preprocess:
    size: tuple[int, int] | None = None
    grayscale: bool = False
    autocontrast: bool = False

    def __post_init__(self):
        if self.size is not None and (len(self.size) != 2 or
                not all(isinstance(v,int) and v > 0 for v in self.size) or
                self.size[0]*self.size[1] > 16_777_216):
            raise ValueError("Invalid preprocessing dimensions")


RAW = Preprocess()


class PreparedFrame:
    """Owned by a processor or an in-flight consumer of an older frame.

    Cached mutable PIL images never escape read(); the explicitly borrowed
    full image is only for existing crop-only consumers, as in stage 2.
    """
    def __init__(self, frame, max_regions, max_region_bytes, metrics):
        self.frame = frame
        self._max_regions = max_regions
        self._max_bytes = max_region_bytes
        self._metrics = metrics
        self._lock = threading.Lock()
        self._borrowed = None
        self._regions = OrderedDict()
        self._bytes = 0
        self._published_stats = (0,0,0)

    @property
    def identity(self):
        f = self.frame
        return f.generation, f.sequence, f.frame_id

    def borrow_full(self):
        with self._lock:
            if self._borrowed is None:
                self._borrowed = self.frame.image()
                self._metrics.add("borrow_misses")
                self._publish_stats()
            else:
                self._metrics.add("borrow_hits")
            return self._borrowed

    def read(self, region, spec=RAW):
        box = checked_box(region, self.frame.target.bbox)
        if box == self.frame.target.bbox and spec == RAW:
            # F9, calibration and other independent full consumers use the
            # original immutable bytes, never a possibly borrowed PIL object.
            return self.frame.image()
        key = (box, spec)
        with self._lock:
            if key in self._regions:
                self._regions.move_to_end(key)
                self._metrics.add("region_hits")
                return self._regions[key][0].copy()
            # All transforms are opt-in. Raw legacy crops stay RGB and retain
            # their exact source pixels and pixel geometry.
            image = self.frame.image(box)
            if spec.grayscale:
                image = image.convert("L")
            if spec.autocontrast:
                image = ImageOps.autocontrast(image)
            if spec.size is not None and spec.size != image.size:
                image = image.resize(spec.size, Image.Resampling.BILINEAR)
            self._metrics.add("region_misses")
            size = image.width*image.height*(1 if image.mode=="L" else 4)
            if self._max_regions and size <= self._max_bytes:
                while self._regions and (
                    len(self._regions) >= self._max_regions or self._bytes+size > self._max_bytes
                ):
                    _, (_, freed) = self._regions.popitem(last=False)
                    self._bytes -= freed
                self._regions[key] = (image, size)
                self._bytes += size
                self._publish_stats()
                return image.copy()
            return image

    def _publish_stats(self):
        self._published_stats=(len(self._regions),self._bytes,
            self.frame.target.width*self.frame.target.height*4 if self._borrowed is not None else 0)

    def stats(self):
        regions,area,borrowed=self._published_stats
        return {"regions":regions,"region_bytes":area,"borrowed_bytes":borrowed}


class FrameProcessor:
    """One current prepared frame; slow consumers may retain their own view."""
    def __init__(self, *, max_regions=32, max_region_bytes=8*1024*1024):
        if max_regions < 0 or max_region_bytes < 0:
            raise ValueError("Invalid frame cache bounds")
        self._max_regions = max_regions
        self._max_bytes = max_region_bytes
        self._lock = threading.Lock()
        self._current = None
        self._watermark = (0,0)
        self._metrics = Counters()

    def prepare(self, frame):
        identity = (frame.generation, frame.sequence, frame.frame_id)
        with self._lock:
            if self._current is not None and self._current.identity == identity:
                self._metrics.add("frame_hits")
                return self._current
            view = PreparedFrame(frame, self._max_regions, self._max_bytes, self._metrics)
            if identity[:2] >= self._watermark:
                self._watermark = identity[:2]
                self._current = view
            self._metrics.add("frame_misses")
            return view

    def image(self, frame, box, borrow_full=False):
        view = self.prepare(frame)
        if borrow_full and box == frame.target.bbox:
            return view.borrow_full()
        return view.read(box)

    def prune(self, frame_id):
        # Called from the GUI: never wait for a busy worker.
        if self._lock.acquire(blocking=False):
            try:
                if self._current is not None and self._current.frame.frame_id != frame_id:
                    self._current = None
            finally:
                self._lock.release()

    def stats(self):
        with self._lock:
            view = self._current
        return {**self._metrics.snapshot(), **(view.stats() if view else {
            "regions":0, "region_bytes":0, "borrowed_bytes":0})}
