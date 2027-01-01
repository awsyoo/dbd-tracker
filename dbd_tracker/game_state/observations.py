"""Capture-derived observation envelope. The legacy clock remains usable by recognizers."""
from dataclasses import dataclass
from enum import Enum
import time
from dbd_tracker.game_state.models import GamePhase, PlayerRole

class Kind(str, Enum):
    PHASE="phase"; MAP="map"; SCOREBOARD="scoreboard"; ROLE="role"

@dataclass(frozen=True, slots=True)
class FrameStamp:
    frame_id: str
    window_epoch: int
    sequence: int
    captured_at: float

    @classmethod
    def from_frame(cls, frame):
        return cls(frame.frame_id,frame.generation,frame.sequence,frame.captured_at)

class FrameTime(float):
    """A numeric legacy timestamp carrying the exact immutable frame identity."""
    def __new__(cls, stamp):
        obj=super().__new__(cls,stamp.captured_at)
        obj.stamp=stamp
        return obj

@dataclass(frozen=True, slots=True)
class Observation:
    kind: Kind
    frame: FrameStamp
    source: str
    processed_at: float
    confidence: float
    match_id: str | None = None
    phase: GamePhase = GamePhase.UNKNOWN
    map_id: str = ""
    role: PlayerRole = PlayerRole.UNKNOWN
    verified: bool = False
    map_exact: bool = False

    @property
    def captured_at(self):return self.frame.captured_at
    @property
    def frame_id(self):return self.frame.frame_id
    @property
    def window_epoch(self):return self.frame.window_epoch

    @classmethod
    def from_time(cls, kind, at, source, **kwargs):
        stamp=getattr(at,"stamp",None)
        if stamp is None:return None
        return cls(kind,stamp,source,time.monotonic(),kwargs.pop("confidence",1.),**kwargs)
