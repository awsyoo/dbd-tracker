"""Presentation-only contracts. No frame or OCR dependencies."""
from dataclasses import dataclass
from enum import Enum


class Lifecycle(str, Enum):
    DISABLED = "disabled"
    WAITING = "waiting"
    VISIBLE = "visible"
    HIDDEN = "hidden"
    PREVIEW = "preview"
    ERROR = "error"
    RECOVERING = "recovering"


@dataclass(frozen=True)
class Context:
    snapshot: object
    game: object
    now: float
    suspended: bool


@dataclass(frozen=True)
class RenderFrame:
    arguments: tuple
    key: object
    count: int = 1
    preview: bool = False


@dataclass(frozen=True)
class Decision:
    state: Lifecycle
    reason: str
    frame: RenderFrame | None = None
