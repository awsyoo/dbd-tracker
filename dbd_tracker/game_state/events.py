from dataclasses import dataclass
from dbd_tracker.game_state.models import Snapshot
from dbd_tracker.game_state.portraits import PortraitResult

@dataclass(frozen=True, slots=True)
class GameEvent:
    before: Snapshot
    after: Snapshot
    at: float
    match_id: str | None
    reason: str
class LobbyEntered(GameEvent): pass
class LobbyExited(GameEvent): pass
class MatchStarted(GameEvent): pass
class MapConfirmed(GameEvent): pass
class MatchEnded(GameEvent): pass
class ScoreboardDetected(GameEvent): pass
class CaptureUnavailable(GameEvent): pass
class CaptureRestored(GameEvent): pass
class GameStateChanged(GameEvent): pass

@dataclass(frozen=True, slots=True)
class TimerReleased(GameEvent):
    payload: tuple = ()

@dataclass(frozen=True, slots=True)
class PortraitsConfirmed(GameEvent):
    result: PortraitResult
