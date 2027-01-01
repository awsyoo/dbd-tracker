"""Centralized visibility policy; focus does not change match identity."""
from dbd_tracker.game_state.models import GamePhase as P
from dbd_tracker.overlays.models import Decision, Lifecycle as L

PHASES = {
    "maps": frozenset((P.MATCH_START, P.MATCH)),
    "timers": frozenset((P.MATCH_START, P.MATCH)),
    "streamers": frozenset((P.LOBBY,)),
}


def visibility(name, context, *, enabled, preview=False):
    if context.suspended:
        return Decision(L.HIDDEN, "hotkey")
    if preview:
        return Decision(L.PREVIEW, "preview")
    if not enabled:
        return Decision(L.DISABLED, "disabled")
    if context.snapshot.phase not in PHASES[name]:
        return Decision(L.WAITING, "phase:" + context.snapshot.phase.value)
    if name=="streamers" and context.snapshot.pending not in (P.UNKNOWN,P.LOBBY):
        return Decision(L.HIDDEN,"lobby_departure_pending")
    if context.game is None:
        return Decision(L.HIDDEN, "no_foreground_game")
    return Decision(L.VISIBLE, "ready")
