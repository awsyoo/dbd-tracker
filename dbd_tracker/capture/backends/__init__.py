"""Contract for native and replay capture implementations."""
from typing import Protocol

from dbd_tracker.capture.frame import CapturedPixels, WindowTarget


class CaptureBackend(Protocol):
    def open(self, target: WindowTarget) -> None:
        """Start one session, bounded even when native initialization fails."""

    def read(self, timeout: float) -> CapturedPixels | None:
        """Return a new frame or None within timeout plus bounded IPC overhead."""

    def close(self) -> None:
        """Release the session within a bounded time, idempotently."""
