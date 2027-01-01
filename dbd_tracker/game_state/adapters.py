"""Legacy detector/result adapters. No controller owns a second game state."""
from dbd_tracker.game_state.models import GamePhase as P, CaptureHealth as C, PlayerRole
from dbd_tracker.game_state.observations import Observation, Kind
from dbd_tracker.map_stats import canonical_map_id

class StateBridge:
    def __init__(self,engine):
        self.engine=engine

    def current(self):
        phase=self.engine.snapshot().phase
        return "match" if phase==P.MATCH_START else phase.value

    def capture_status(self,service):
        latest=service.buffer.latest(max_age=1.5)
        value=service.status.value
        health=(C.RUNNING if value=="running" and latest is not None else
                C.RECOVERING if value in ("connecting","recovering") else
                C.WAITING if value=="stopped" else C.UNAVAILABLE)
        self.engine.set_capture(health,latest.generation if latest is not None else None)
    def _submit(self,kind,at,source,**kwargs):
        # Identity is resolved in the owner thread from the original frame
        # interval, never from the time the detector completed.
        s=self.engine.session_for(getattr(at,"stamp",None))
        o=Observation.from_time(kind,at,source,match_id=s.match_id if s else None,
                                confidence=1. if kwargs.get("verified") else .8,**kwargs)
        return self.engine.observe(o)
    def phase(self,evidence,at):
        try:phase=P(evidence.phase)
        except ValueError:phase=P.UNKNOWN
        self._submit(Kind.SCOREBOARD if evidence.scoreboard else Kind.PHASE,at,"phase",
                     phase=phase,verified=evidence.scoreboard)
        if evidence.map_id:self.map_observation(evidence.map_id,at,evidence.map_verified,"phase")
        if evidence.role:self.role(evidence.role,at)
    def map_observation(self,map_id,at,verified=False,source="map"):
        map_id=canonical_map_id(map_id)
        if not map_id:return False
        # An independently verified intro is positive loading evidence.
        # Keep the same two-distinct-frame phase confirmation and age checks.
        if verified and source=="map_watch" and self.engine.snapshot().phase in (P.UNKNOWN,P.MENU,P.SEARCH,P.LOBBY,P.RESULTS):
            self._submit(Kind.PHASE,at,source,phase=P.LOADING,verified=True)
        return bool(self._submit(Kind.MAP,at,source,map_id=map_id,verified=verified))
    def lobby_observation(self,at):
        return self._submit(Kind.PHASE,at,"lobby_controls",phase=P.LOBBY)
    def scoreboard(self,at):
        return self._submit(Kind.SCOREBOARD,at,"scoreboard_watch",verified=True)
    def results_hint(self,at):
        return self._submit(Kind.PHASE,at,"timeline",phase=P.RESULTS)
    def role(self,role,at):
        try:role=PlayerRole(role)
        except ValueError:return False
        return self._submit(Kind.ROLE,at,"hud",role=role)
    def match_for(self,at):
        s=self.engine.at_capture(at)
        return s.match_id if s else ""
    def map_for(self,at):
        s=self.engine.at_capture(at)
        return s.map_id if s else ""
    def map_hint(self):
        s=self.engine.snapshot()
        return s.session.map_id if s.session and self.engine.allows("maps") else ""
    def valid_live(self,at,match_id=None):
        f=getattr(at,"stamp",None);s=self.engine.snapshot()
        if f is None or f.window_epoch!=s.window_epoch or s.capture!=C.RUNNING:return False
        owner=self.engine.session_for(f)
        return bool(owner and owner.match_id==s.match_id and (not match_id or owner.match_id==match_id))

    def valid_lobby(self,at):
        f=getattr(at,"stamp",None);s=self.engine.snapshot()
        return bool(f and f.window_epoch==s.window_epoch and s.capture==C.RUNNING and s.phase==P.LOBBY and s.pending in (P.UNKNOWN,P.LOBBY) and f.captured_at>=s.phase_at)

    def timer_release(self,*payload):
        seen=payload[5]
        if self.valid_live(seen):self.engine.timer_release(seen,payload)
