"""Read-only contracts: game, capture, inference and storage are independent."""
from dataclasses import dataclass
from enum import Enum

class GamePhase(str, Enum):
    UNKNOWN="unknown"; MENU="menu"; SEARCH="search"; LOBBY="lobby"
    LOADING="loading"; MATCH_START="match_start"; MATCH="match"; RESULTS="results"

class CaptureHealth(str, Enum):
    WAITING="waiting"; RUNNING="running"; UNAVAILABLE="unavailable"; RECOVERING="recovering"

class RecognitionStatus(str, Enum):
    IDLE="idle"; PROCESSING="processing"; ERROR="error"; COMPLETE="complete"

class SaveStatus(str, Enum):
    DRAFT="draft"; REVIEW="review"; SAVING="saving"; SAVED="saved"; ERROR="error"

class PlayerRole(str, Enum):
    UNKNOWN="unknown"; SURVIVOR="survivor"; KILLER="killer"

@dataclass(frozen=True, slots=True)
class Session:
    match_id: str
    started_at: float
    start_sequence: int
    window_epoch: int
    partial: bool = True
    map_id: str = ""
    map_sequence: int = 0
    role: PlayerRole = PlayerRole.UNKNOWN
    ended_at: float | None = None
    ended_sequence: int | None = None
    closed_at: float | None = None
    closed_sequence: int | None = None
    recognition: RecognitionStatus = RecognitionStatus.IDLE
    save: SaveStatus = SaveStatus.DRAFT

@dataclass(frozen=True, slots=True)
class Snapshot:
    phase: GamePhase = GamePhase.UNKNOWN
    capture: CaptureHealth = CaptureHealth.WAITING
    window_epoch: int = 0
    session: Session | None = None
    revision: int = 0
    phase_at: float = 0.
    lobby_epoch: int = 0
    pending: GamePhase = GamePhase.UNKNOWN
    reason: str = "startup"

    @property
    def match_id(self):
        return self.session.match_id if self.session else None
