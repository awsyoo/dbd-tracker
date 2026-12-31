"""Freshness checks for work admission; game-state decisions remain in stage 2."""
from math import isfinite
import time


def fresh(captured_at, max_age, *, now=None, allow_missing=False):
    if captured_at is None:
        return allow_missing
    now=time.monotonic() if now is None else now
    return all(isfinite(v) for v in (now,captured_at,max_age)) and 0 <= now-captured_at < max_age
