"""Pure phase transition rules. Missing/unknown samples are not boundaries."""
from dbd_tracker.game_state.models import GamePhase as P

ACTIVE=frozenset((P.LOADING,P.MATCH_START,P.MATCH,P.RESULTS))
GAMEPLAY=frozenset((P.MATCH_START,P.MATCH))
IDLE=frozenset((P.MENU,P.SEARCH,P.LOBBY))
MODULES={
    "maps":frozenset((P.LOADING,P.MATCH_START,P.MATCH)),
    "timers":GAMEPLAY,
    "streamers":frozenset((P.LOBBY,)),
    "timeline":frozenset((P.LOADING,P.MATCH_START,P.MATCH)),
    "scoreboard":frozenset(P),
    "f9":frozenset(P),
}
def allows(phase,module):
    return phase in MODULES[module]

def decision(current, observed, *, exact_scoreboard=False):
    if observed==P.UNKNOWN:return None,"no positive evidence"
    if observed==P.RESULTS and exact_scoreboard:return P.RESULTS,"verified scoreboard"
    if current==P.RESULTS and observed in GAMEPLAY:
        return None,"post-results HUD may be spectating; need new lobby/loading"
    if current in GAMEPLAY and observed==P.LOADING:
        return None,"intro may persist over gameplay"
    if observed==P.MATCH:
        return (P.MATCH_START if current==P.LOADING else P.MATCH),"confirmed gameplay"
    return observed,"positive phase evidence"
