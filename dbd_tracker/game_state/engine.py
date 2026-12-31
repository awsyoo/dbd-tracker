"""Single writer on the GUI thread, immutable snapshots for all consumers."""
from collections import deque
from dataclasses import replace
import threading
import time
import math
from dbd_tracker.game_state import events as E
from dbd_tracker.game_state.event_bus import EventBus
from dbd_tracker.game_state.models import Snapshot, GamePhase as P, CaptureHealth as C, PlayerRole
from dbd_tracker.game_state.machine import ACTIVE, IDLE, decision, allows
from dbd_tracker.game_state.observations import Kind
from dbd_tracker.game_state.session import new_session, contains
from dbd_tracker.game_state.validation import validate
from dbd_tracker.game_state.portraits import PortraitValidator

class GameStateEngine:
    def __init__(self,clock=time.monotonic):
        self.clock=clock;self._owner=threading.get_ident()
        self._snapshot=Snapshot();self._sessions=()
        self._pending=None;self._hits=0;self._phase_seq=0
        self._seen=deque(maxlen=512);self._map_pending={}
        self._journal=deque(maxlen=100);self.bus=EventBus();self._dispatch=False
        self._portraits=PortraitValidator()
    def _writer(self):
        if threading.get_ident()!=self._owner or self._dispatch:
            raise RuntimeError("Game state mutations require its owning thread, outside subscribers")
    def snapshot(self):return self._snapshot
    def sessions(self):return self._sessions
    def session(self,match_id):
        return next((s for s in reversed(self._sessions) if s.match_id==match_id),None)
    def session_for(self,frame):
        if frame is None:return None
        return next((s for s in reversed(self._sessions) if contains(s,frame)),None)
    def at_capture(self,at):
        stamp=getattr(at,"stamp",None)
        if stamp is not None:return self.session_for(stamp)
        return next((s for s in reversed(self._sessions) if s.started_at<=at and (s.closed_at is None or at<s.closed_at)),None)
    def allows(self,module):return allows(self._snapshot.phase,module)
    def journal(self):return tuple(self._journal)
    def _note(self,reason,o=None):
        self._journal.append((self.clock(),reason,o.source if o else "",o.frame_id if o else "",self._snapshot.match_id))
    def _store(self,s):
        old=tuple(x for x in self._sessions if x.match_id!=s.match_id)
        self._sessions=tuple(sorted((*old,s),key=lambda x:x.start_sequence))[-64:]
    def _publish(self,before,after,reason,at,items=()):
        after=replace(after,revision=before.revision+1,reason=reason)
        self._snapshot=after;self._note(reason)
        self._dispatch=True
        try:
            for cls,mid in (*items,(E.GameStateChanged,after.match_id)):
                self.bus.publish(cls(before,after,at,mid,reason))
        finally:self._dispatch=False
    def set_capture(self,health,epoch=None):
        self._writer();before=self._snapshot
        new_epoch=before.window_epoch if epoch is None else max(before.window_epoch,epoch)
        if health==before.capture and new_epoch==before.window_epoch:return
        if new_epoch!=before.window_epoch or health!=C.RUNNING:
            self._pending=None;self._hits=0
            self._portraits.interrupt()
        events=[]
        if before.capture!=C.RUNNING and health==C.RUNNING:events.append((E.CaptureRestored,before.match_id))
        elif before.capture==C.RUNNING and health!=C.RUNNING:events.append((E.CaptureUnavailable,before.match_id))
        self._publish(before,replace(before,capture=health,window_epoch=new_epoch,pending=P.UNKNOWN),"capture "+health.value,self.clock(),events)
    def _replace_session(self,session,reason,at,event=None):
        self._store(session);before=self._snapshot
        if before.match_id==session.match_id:
            self._publish(before,replace(before,session=session),reason,at,((event,session.match_id),) if event else ())
        else:
            self._note(reason+" (archived)")
            if event:
                self._dispatch=True
                try:self.bus.publish(event(before,before,at,session.match_id,reason))
                finally:self._dispatch=False
    def update_session(self,match_id,*,recognition=None,save=None,role=None):
        self._writer();s=self.session(match_id)
        if not s:return False
        s=replace(s,recognition=recognition if recognition is not None else s.recognition,
                  save=save if save is not None else s.save,role=role if role is not None else s.role)
        self._replace_session(s,"session status",self.clock());return True
    def observe(self,o):
        self._writer()
        if o is None:return False
        now=self.clock();error=validate(o,now)
        if error:self._note(error,o);return False
        key=(o.kind,o.frame_id)
        if key in self._seen:return False
        self._seen.append(key)
        b=self._snapshot;f=o.frame;session=self.session_for(f)
        if o.match_id and (not session or session.match_id!=o.match_id):
            self._note("session mismatch",o);return False
        # Historical map evidence may enrich the exact archived session but
        # can never change phase, current map or an unrelated match.
        if o.kind==Kind.MAP:
            if session is None or (session.match_id==b.match_id and (f.window_epoch!=b.window_epoch or b.capture!=C.RUNNING)):
                self._note("map has no live or archived session",o);return False
            if f.sequence<session.map_sequence or not o.map_id or (session.ended_sequence is not None and f.sequence>session.ended_sequence):return False
            if session.map_id==o.map_id:return False
            if session.closed_sequence is not None and f.window_epoch<session.window_epoch:return False
            old=self._map_pending.get(session.match_id)
            count=old[1]+1 if old and old[0]==o.map_id and f.sequence>old[2] else 1
            self._map_pending[session.match_id]=(o.map_id,count,f.sequence)
            self._map_pending={k:v for k,v in self._map_pending.items() if self.session(k)}
            if o.verified or count>=2:
                if session.map_id and session.map_id!=o.map_id:
                    self._note("conflicting confirmed map",o);return False
                self._replace_session(replace(session,map_id=o.map_id,map_sequence=f.sequence),"confirmed map",f.captured_at,E.MapConfirmed)
                return True
            return False
        if f.window_epoch!=b.window_epoch or b.capture!=C.RUNNING:
            self._note("old epoch or unavailable capture",o);return False
        if o.kind==Kind.ROLE:
            if session and session.match_id==b.match_id and o.role!=PlayerRole.UNKNOWN and session.role==PlayerRole.UNKNOWN:
                self.update_session(session.match_id,role=o.role);return True
            return False
        if f.sequence<self._phase_seq or (f.sequence==self._phase_seq and o.kind!=Kind.SCOREBOARD):
            self._note("old phase observation",o);return False
        observed=P.RESULTS if o.kind==Kind.SCOREBOARD else o.phase
        target,reason=decision(b.phase,observed,exact_scoreboard=o.kind==Kind.SCOREBOARD and o.verified)
        if target is None:
            self._note(reason,o);return False
        self._phase_seq=f.sequence
        if observed==self._pending and f.captured_at-self._pending_frame.captured_at<=8:self._hits+=1
        else:self._pending=observed;self._pending_frame=f;self._hits=1
        if not (self._hits>=2 or o.kind==Kind.SCOREBOARD and o.verified):
            self._snapshot=replace(b,pending=observed);return False
        boundary=self._pending_frame
        if target==b.phase:
            return False
        s=b.session;items=[]
        if b.phase==P.LOBBY and target!=P.LOBBY:items.append((E.LobbyExited,b.match_id))
        if target==P.LOBBY and b.phase!=P.LOBBY:items.append((E.LobbyEntered,None))
        if s and target in IDLE:
            if s.ended_at is None:
                s=replace(s,ended_at=boundary.captured_at,ended_sequence=boundary.sequence)
                items.append((E.MatchEnded,s.match_id))
            s=replace(s,closed_at=boundary.captured_at,closed_sequence=boundary.sequence);self._store(s);s=None
        if s and b.phase==P.RESULTS and target==P.LOADING:
            self._store(replace(s,closed_at=boundary.captured_at,closed_sequence=boundary.sequence));s=None
        if target in ACTIVE and s is None:
            s=new_session(boundary,partial=target!=P.LOADING);self._store(s)
            items.append((E.MatchStarted,s.match_id))
        if target==P.RESULTS and s:
            if s.ended_at is None:
                s=replace(s,ended_at=boundary.captured_at,ended_sequence=boundary.sequence);self._store(s)
                items.append((E.MatchEnded,s.match_id))
            items.append((E.ScoreboardDetected,s.match_id))
        self._note(reason,o)
        self._publish(b,replace(b,phase=target,session=s,phase_at=boundary.captured_at,
                                pending=P.UNKNOWN,lobby_epoch=b.lobby_epoch+(target==P.LOBBY)),reason,boundary.captured_at,items)
        self._hits=0;self._pending=None
        return True

    def resolve_scoreboard(self,at):
        self._writer();f=getattr(at,"stamp",None)
        if f is None:return None
        known=self.session_for(f)
        b=self._snapshot
        if (f.window_epoch==b.window_epoch and b.capture==C.RUNNING and
                f.sequence>=self._phase_seq and 0<=self.clock()-f.captured_at<=20):
            from dbd_tracker.game_state.observations import Observation
            self.observe(Observation(Kind.SCOREBOARD,f,"verified_f9",self.clock(),1.,verified=True))
            known=self.session_for(f)
        if known:return known
        s=replace(new_session(f,partial=True),ended_at=f.captured_at,ended_sequence=f.sequence,
                  closed_at=f.captured_at,closed_sequence=f.sequence+1)
        self._store(s);self._note("retained scoreboard without live boundary")
        return s

    def timer_release(self,at,payload):
        self._writer();s=self._snapshot
        if not s.match_id or not self.allows("timers"):return
        self._dispatch=True
        try:self.bus.publish(E.TimerReleased(s,s,at,s.match_id,"HUD release",tuple(payload)))
        finally:self._dispatch=False

    def observe_portraits(self,frame,layout,readings,*,match_id=None):
        """Only the core can confirm gameplay portrait changes."""
        self._writer();s=self._snapshot
        if (frame is None or not frame.frame_id or frame.sequence<=0 or
                frame.window_epoch!=s.window_epoch or s.capture!=C.RUNNING or
                not self.allows("timers") or not s.session or s.session.ended_at is not None or
                not math.isfinite(frame.captured_at) or not 0<=self.clock()-frame.captured_at<=2.5):
            return False
        owner=self.session_for(frame)
        if not owner or owner.match_id!=s.match_id or (match_id is not None and match_id!=s.match_id):
            return False
        result=self._portraits.observe(s.match_id,frame,layout,tuple(readings))
        if result is None:return False
        self._dispatch=True
        try:self.bus.publish(E.PortraitsConfirmed(s,s,frame.captured_at,s.match_id,"confirmed portrait frame",result))
        finally:self._dispatch=False
        return True
