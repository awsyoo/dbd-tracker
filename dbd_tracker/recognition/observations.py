"""Lightweight immutable visual evidence contracts (no inference dependencies)."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PortraitReading:
    # Strength is evidence similarity, not a calibrated probability.
    state: str | None
    strength: float
    deep_wound: bool | None = None
