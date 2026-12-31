"""Bounded aggregate counters only. No snapshots, OCR text or player names."""
from collections import Counter
import threading


class Counters:
    def __init__(self):
        self._values = Counter()
        self._lock = threading.Lock()

    def add(self, name, amount=1):
        with self._lock:
            self._values[name] += amount

    def snapshot(self):
        with self._lock:
            return dict(self._values)
