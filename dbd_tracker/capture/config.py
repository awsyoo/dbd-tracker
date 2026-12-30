"""Capture-engine preferences, separate from each recognizer's rate cap."""
import math


DEFAULT_CAPTURE = {"backend": "wgc", "fps": 12., "background": False}


def normalize_capture(value):
    value = value if isinstance(value, dict) else {}
    backend = value.get("backend")
    if backend not in ("wgc", "gdi"):
        backend = DEFAULT_CAPTURE["backend"]
    try:
        raw = value.get("fps", DEFAULT_CAPTURE["fps"])
        if isinstance(raw, bool):
            raise ValueError
        fps = float(str(raw).replace(",", "."))
        if not math.isfinite(fps) or not 5 <= fps <= 30:
            raise ValueError
        fps = round(fps, 1)
    except (ValueError, TypeError):
        fps = DEFAULT_CAPTURE["fps"]
    return {"backend": backend, "fps": fps,
            "background": value.get("background") is True}
