"""Client-relative regions, independent of monitor origin or resolution."""
from dataclasses import dataclass
from math import ceil, floor, isfinite


@dataclass(frozen=True, slots=True)
class Region:
    left: float
    top: float
    right: float
    bottom: float

    def __post_init__(self):
        v = (self.left, self.top, self.right, self.bottom)
        if not all(isfinite(x) for x in v) or not (
            0 <= self.left < self.right <= 1 and 0 <= self.top < self.bottom <= 1
        ):
            raise ValueError("Invalid normalized client region")

    def screen_box(self, bbox):
        x, y, r, b = bbox
        width, height = r-x, b-y
        if width <= 0 or height <= 0:
            raise ValueError("Invalid client bounds")
        return (x + floor(self.left*width), y + floor(self.top*height),
                min(r, x + ceil(self.right*width)), min(b, y + ceil(self.bottom*height)))


def checked_box(region, bbox):
    box = region.screen_box(bbox) if isinstance(region, Region) else tuple(region)
    if len(box) != 4 or not all(isinstance(value, int) for value in box):
        raise ValueError("Expected integer client-relative screen coordinates")
    l, t, r, b = box
    x, y, x2, y2 = bbox
    if not (x <= l < r <= x2 and y <= t < b <= y2):
        raise ValueError("Region outside captured client")
    return box
